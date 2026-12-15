allprojects {
    repositories {
        google()
        mavenCentral()
    }
}

val flutterBuild = rootProject.layout.buildDirectory.dir("../../build").get()
rootProject.layout.buildDirectory.value(flutterBuild)

subprojects {
    layout.buildDirectory.value(flutterBuild.dir(name))
}
subprojects {
    evaluationDependsOn(":app")
}

tasks.register<Delete>("clean") {
    delete(rootProject.layout.buildDirectory)
}
