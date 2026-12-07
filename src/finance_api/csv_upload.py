"""Authenticated multipart streaming with a limit on actual CSV file bytes."""

from fastapi import Request
from python_multipart import MultipartParser
from python_multipart.exceptions import FormParserError
from python_multipart.multipart import parse_options_header
from starlette.requests import ClientDisconnect

from .csv_import import MAX_CSV_BYTES, CsvRejected, CsvTooLarge, issue


def invalid_upload() -> CsvRejected:
    return CsvRejected([issue(1, "file", "Cần đúng một file CSV trong multipart hoàn chỉnh, trường file.")])


class CsvUpload:
    def __init__(self):
        self.content = bytearray()
        self.parts = 0
        self.ended = False
        self.headers = {}
        self.header_name = bytearray()
        self.header_value = bytearray()

    def on_part_begin(self):
        self.parts += 1
        if self.parts != 1:
            raise invalid_upload()

    def on_header_field(self, data: bytes, start: int, end: int):
        self.header_name.extend(data[start:end])

    def on_header_value(self, data: bytes, start: int, end: int):
        self.header_value.extend(data[start:end])

    def on_header_end(self):
        name = bytes(self.header_name).lower()
        if name in self.headers:
            raise invalid_upload()
        self.headers[name] = bytes(self.header_value)
        self.header_name.clear()
        self.header_value.clear()

    def on_headers_finished(self):
        disposition, options = parse_options_header(self.headers.get(b"content-disposition", b""))
        if disposition != b"form-data" or options.get(b"name") != b"file" or b"filename" not in options:
            raise invalid_upload()

    def on_part_data(self, data: bytes, start: int, end: int):
        if len(self.content) + end - start > MAX_CSV_BYTES:
            raise CsvTooLarge()
        self.content.extend(data[start:end])

    def on_end(self):
        self.ended = True


async def read_csv_upload(request: Request) -> bytes:
    content_type, options = parse_options_header(request.headers.get("content-type", ""))
    boundary = options.get(b"boundary")
    if content_type != b"multipart/form-data" or not boundary:
        raise invalid_upload()
    upload = CsvUpload()
    callbacks = {name: getattr(upload, name) for name in (
        "on_part_begin", "on_header_field", "on_header_value", "on_header_end",
        "on_headers_finished", "on_part_data", "on_end")}
    try:
        parser = MultipartParser(boundary, callbacks)
        received = 0
        async for chunk in request.stream():
            # The single allowed part has at most eight bounded headers. Framing
            # gets 64 KiB extra; the actual file limit is enforced in the callback.
            received += len(chunk)
            if received > MAX_CSV_BYTES + 64 * 1024:
                raise CsvTooLarge()
            for offset in range(0, len(chunk), 64 * 1024):
                parser.write(chunk[offset:offset + 64 * 1024])
        parser.finalize()
    except (FormParserError, ClientDisconnect):
        raise invalid_upload() from None
    # python-multipart.finalize() does not currently verify the closing boundary.
    if upload.parts != 1 or not upload.ended:
        raise invalid_upload()
    return bytes(upload.content)
