"""Owner-scoped personal categories; canonical groups remain stable for ML."""
import sqlite3
from typing import Literal
from uuid import uuid4

from fastapi import APIRouter, Depends, Response
from pydantic import Field, model_validator

from .classification import settle_pending
from .models import CategoryCode, StrictModel
from .sepay_client import BankingError
from .wallets import audit, normalize


Icon = Literal['category', 'coffee', 'food', 'shopping', 'transport', 'home', 'utilities', 'entertainment',
               'health', 'school', 'gift', 'work', 'money', 'pets', 'travel']


class CustomCategoryInput(StrictModel):
    name: str = Field(min_length=1, max_length=60)
    category: CategoryCode
    type: Literal['income', 'expense']
    icon: Icon = 'category'
    color: Literal['blue', 'teal', 'rose', 'amber', 'violet'] = 'blue'

    @model_validator(mode='after')
    def valid_group(self):
        self.name = self.name.strip()
        if not self.name or not compatible(self.category, self.type):
            raise ValueError('Choose a valid name and matching income/expense group')
        return self


class CustomCategoryPatch(StrictModel):
    name: str | None = Field(default=None, min_length=1, max_length=60)
    icon: Icon | None = None
    color: Literal['blue', 'teal', 'rose', 'amber', 'violet'] | None = None
    archived: bool | None = None

    @model_validator(mode='after')
    def valid_patch(self):
        if not self.model_fields_set or any(getattr(self, k) is None for k in self.model_fields_set):
            raise ValueError('Supply non-null editable fields')
        if self.name is not None:
            self.name = self.name.strip()
            if not self.name:
                raise ValueError('Name cannot be blank')
        return self


def compatible(category, kind):
    return category != 'transfer' and (category == 'other' or
        (kind == 'income') == (category in ('salary', 'bonus')))


def resolve_custom(conn, user_id, category_id, kind, *, allow_archived=False):
    row = conn.execute('SELECT * FROM custom_categories WHERE user_id=? AND category_id=?',
                       (user_id, category_id)).fetchone()
    if row is None or row['type'] != kind or (row['archived'] and not allow_archived):
        raise BankingError(422, 'INVALID_CUSTOM_CATEGORY', 'Danh mục không còn sử dụng được cho giao dịch này.')
    return row['category']


def register_categories(app, current_user, bearer):
    def no_cache(response: Response):
        response.headers['Cache-Control'] = 'no-store'

    router = APIRouter(dependencies=[Depends(bearer), Depends(no_cache)], tags=['Categories'],
        responses={401:{'description':'Authentication required'},403:{'description':'CSRF required'},
                   404:{'description':'Not found'},409:{'description':'Conflict'},422:{'description':'Invalid input'}})

    @router.get('/custom-categories', operation_id='listCustomCategories')
    def listing(owner=Depends(current_user)):
        with app.state.db.connect() as conn:
            return {'items': [dict(r) | {'archived': bool(r['archived'])} for r in conn.execute(
                '''SELECT c.*,(SELECT COUNT(*) FROM transaction_categories t
                    WHERE t.user_id=c.user_id AND t.custom_category_id=c.category_id) AS transaction_count,
                    (SELECT COUNT(*) FROM category_rules r
                    WHERE r.user_id=c.user_id AND r.custom_category_id=c.category_id) AS rule_count
                    FROM custom_categories c WHERE c.user_id=? ORDER BY c.archived,c.name''', (owner.user_id,))]}

    @router.post('/custom-categories', status_code=201, operation_id='createCustomCategory')
    def create(payload: CustomCategoryInput, owner=Depends(current_user)):
        cid = 'cat-' + uuid4().hex
        try:
            with app.state.db.connect() as conn, conn:
                conn.execute('INSERT INTO custom_categories VALUES (?,?,?,?,?,?,?,?,0)',
                    (owner.user_id, cid, payload.name, normalize(payload.name), payload.category,
                     payload.type, payload.icon, payload.color))
        except sqlite3.IntegrityError:
            raise BankingError(409, 'DUPLICATE_CATEGORY', 'Tên danh mục đã tồn tại trong nhóm Thu/Chi này.') from None
        settle_pending(app.state.db, owner.user_id)
        return {'category_id': cid, **payload.model_dump(), 'archived': False}

    @router.patch('/custom-categories/{category_id}', operation_id='updateCustomCategory')
    def update(category_id: str, payload: CustomCategoryPatch, owner=Depends(current_user)):
        changes = payload.model_dump(exclude_unset=True)
        if 'name' in changes:
            changes['normalized_name'] = normalize(changes['name'])
        try:
            with app.state.db.connect() as conn, conn:
                conn.execute('BEGIN IMMEDIATE')
                if not conn.execute('SELECT 1 FROM custom_categories WHERE user_id=? AND category_id=?',
                                    (owner.user_id, category_id)).fetchone():
                    raise BankingError(404, 'NOT_FOUND', 'Không tìm thấy danh mục.')
                conn.execute('UPDATE custom_categories SET ' + ','.join(k+'=?' for k in changes)
                    + ' WHERE user_id=? AND category_id=?', [*changes.values(), owner.user_id, category_id])
                row = dict(conn.execute('SELECT * FROM custom_categories WHERE user_id=? AND category_id=?',
                                        (owner.user_id, category_id)).fetchone())
        except sqlite3.IntegrityError:
            raise BankingError(409, 'DUPLICATE_CATEGORY', 'Tên danh mục đã tồn tại trong nhóm Thu/Chi này.') from None
        settle_pending(app.state.db, owner.user_id)
        return row | {'archived': bool(row['archived'])}

    @router.delete('/custom-categories/{category_id}', status_code=204, operation_id='deleteCustomCategory')
    def delete(category_id: str, owner=Depends(current_user)):
        """Transactions stay, filed under the category's group; rules that used it go with it."""
        key = (owner.user_id, category_id)
        with app.state.db.connect() as conn, conn:
            conn.execute('BEGIN IMMEDIATE')
            row = conn.execute('SELECT * FROM custom_categories WHERE user_id=? AND category_id=?', key).fetchone()
            if row is None:
                raise BankingError(404, 'NOT_FOUND', 'Không tìm thấy danh mục.')
            used = [r[0] for r in conn.execute(
                'SELECT transaction_id FROM transaction_categories WHERE user_id=? AND custom_category_id=?', key)]
            for tid in used:
                audit(conn, owner.user_id, tid, {'custom_category_id': category_id, 'custom_category_name': row['name']},
                      {'custom_category_id': None, 'custom_category_name': None})
            if row['category'] == 'other':
                # Without the name, "other" no longer says what the person chose, so it must not be remembered.
                conn.execute('''DELETE FROM classification_feedback WHERE user_id=? AND transaction_id IN
                    (SELECT transaction_id FROM transaction_categories WHERE user_id=? AND custom_category_id=?)''',
                    (owner.user_id, *key))
                # What was filed here without asking has lost its only reason, so it waits for an answer again.
                conn.execute('''UPDATE transaction_details SET classification_source='default',needs_review=1
                    WHERE user_id=? AND classification_source<>'manual' AND transfer_id IS NULL AND transaction_id IN
                    (SELECT transaction_id FROM transaction_categories WHERE user_id=? AND custom_category_id=?)''',
                    (owner.user_id, *key))
            conn.execute('DELETE FROM transaction_categories WHERE user_id=? AND custom_category_id=?', key)
            conn.execute('DELETE FROM category_rules WHERE user_id=? AND custom_category_id=?', key)
            conn.execute('DELETE FROM custom_categories WHERE user_id=? AND category_id=?', key)
        settle_pending(app.state.db, owner.user_id)
        return Response(status_code=204)

    app.include_router(router)
