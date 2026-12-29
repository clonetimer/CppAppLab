"""S13 installation choices and the isolated two-version upgrade exercise."""
from pathlib import Path

OPTIONS = {13: {
    "app": ("install(TARGETS todo_desktop RUNTIME DESTINATION .)",
            "install(TARGETS todo RUNTIME DESTINATION .)"),
    "plugin": ("install(TARGETS task_duplicates DESTINATION task_plugins)",
               "install(TARGETS task_duplicates DESTINATION .)"),
    "data": ("target_compile_definitions(todo_desktop PRIVATE USER_STORAGE=1)",
             "target_compile_definitions(todo_desktop PRIVATE USER_STORAGE=0)"),
}}
TIPS = {13: {
    "app": ("安装窗口程序", "核对安装目录的入口。todo 是命令行程序，桌面程序由哪个目标构建？"),
    "plugin": ("安装插件", "宿主只从程序旁的 task_plugins 查找重复标题模块。核对目录和模块名称。"),
    "data": ("保留用户数据", "换到全新安装目录后，旧数据库和设置应仍可找到。选择独立于程序目录的用户数据位置。"),
}}

TEMPLATE = """# Install the desktop entry point.
__app__

# The module must be in the directory used by QPluginLoader.
__plugin__

# Use the per-user data folder, independent of this installation.
__data__
"""

CMAKE = """
include(cmake/install.cmake)
target_compile_definitions(todo_desktop PRIVATE TASKBOOK_RELEASE=2)
if(BUILD_TESTING)
    target_compile_definitions(desktop_test PRIVATE TASKBOOK_RELEASE=2)
endif()
# Build a separate version 1 to test an upgrade, never install it.
add_executable(todo_previous EXCLUDE_FROM_ALL src/desktop.cpp)
target_link_libraries(todo_previous PRIVATE task_core Qt6::Widgets Qt6::Sql)
target_compile_definitions(todo_previous PRIVATE TASKBOOK_RELEASE=1 USER_STORAGE=1)
"""

TOOLS = """
# Report the selected Qt distribution, independent of the current directory.
add_executable(qt_paths EXCLUDE_FROM_ALL tools/qt_paths.cpp)
target_link_libraries(qt_paths PRIVATE Qt6::Core)
"""

_PATHS = r"""#include <QCoreApplication>
#include <QLibraryInfo>
#include <iostream>

int main(int argc, char** argv) {
    QCoreApplication app(argc, argv);
    std::cout << QLibraryInfo::path(QLibraryInfo::PluginsPath).toUtf8().constData() << '\n'
              << QLibraryInfo::path(QLibraryInfo::BinariesPath).toUtf8().constData() << '\n';
}
"""

_CHECK_SCHEMA = r"""        // Check the version before even creating the initial table. Keep the
        // check and CREATE in one transaction so a concurrent upgrade cannot race us.
        if (!db_.transaction()) return;
        QSqlQuery schema(db_);
        const bool supported = schema.exec("PRAGMA user_version") && schema.next()
                            && schema.value(0).toInt() <= TASKBOOK_RELEASE;
        schema.finish();
        if (!supported) {
            db_.rollback();
            return;
        }
"""

_COMMIT_SCHEMA = r"""        if (!ready_ || !db_.commit()) {
            db_.rollback();
            ready_ = false;
        }
"""

_UPGRADE = r"""#include <QFile>
#include <QTemporaryDir>
#include <iostream>

// Version 2 adds a searchable title index. A failed migration leaves the old schema intact.
static bool migrate(const QString& folder) {
    const auto connection = QStringLiteral("schema-upgrade");
    const bool ok = [&] {
        auto db = QSqlDatabase::addDatabase("QSQLITE", connection);
        db.setDatabaseName(folder + "/tasks.sqlite");
        if (!db.open() || !db.transaction()) return false;
        QSqlQuery query(db);
        if (!query.exec("PRAGMA user_version") || !query.next()) return false;
        const int version = query.value(0).toInt();
        query.finish();
        if (version > TASKBOOK_RELEASE) return false;
        if (version < 2 && TASKBOOK_RELEASE == 2 &&
            !query.exec("CREATE INDEX IF NOT EXISTS tasks_title ON tasks(title)")) return false;
        if (version < TASKBOOK_RELEASE &&
            !query.exec(QStringLiteral("PRAGMA user_version = %1").arg(TASKBOOK_RELEASE))) return false;
        return db.commit();
    }();
    QSqlDatabase::removeDatabase(connection);
    return ok;
}

static bool futureSchemaUntouched() {
    QTemporaryDir scratch;
    if (!scratch.isValid()) return false;
    const auto path = scratch.path() + "/tasks.sqlite";
    const auto connection = QStringLiteral("future-schema-test");
    const bool created = [&] {
        auto db = QSqlDatabase::addDatabase("QSQLITE", connection);
        db.setDatabaseName(path);
        if (!db.open()) return false;
        QSqlQuery query(db);
        return query.exec("CREATE TABLE tasks_v3(description TEXT)")
            && query.exec("INSERT INTO tasks_v3 VALUES('keep this row')")
            && query.exec("PRAGMA user_version = 3");
    }();
    QSqlDatabase::removeDatabase(connection);
    QFile file(path);
    if (!created || !file.open(QIODevice::ReadOnly)) return false;
    const auto original = file.readAll();
    file.close();
    {
        SqliteStore store(scratch.path());
        if (store.ready()) return false;
    }
    if (migrate(scratch.path()) || !file.open(QIODevice::ReadOnly)) return false;
    return !original.isEmpty() && file.readAll() == original;
}

static QString userFolder(const QString& base) {
#if USER_STORAGE
    return base;
#else
    return QCoreApplication::applicationDirPath() + "/user-data";
#endif
}

// The test driver supplies a private home. Never seed the learner's live task list.
static int probe(const QString& mode, const QString& home) {
    if (!QDir::isAbsolutePath(home) || !QFileInfo(home).isDir()) return 3;
    const auto folder = userFolder(home + "/CppAppLab/TaskBook");
    const QString title = QStringLiteral("  周报 'A'  ");
    const bool seed = mode == "--seed-v1";
    if (seed != (TASKBOOK_RELEASE == 1)) return 4;
    if (seed || mode == "--self-test") {
        SqliteStore store(folder);
        if (!store.ready() || !migrate(folder) || !store.titles().isEmpty()) return 5;
        TaskService service(store);
        TaskWindow window(service, {});
        bindPreferences(window, store);
        window.show();
        window.input->setText(title);
        window.addButton->click();
        window.compactBox->click();
        QApplication::processEvents();
        if (window.list->count() != 1 || !store.compact()) return 6;
    }
    SqliteStore store(folder);
    if (!store.ready() || !migrate(folder) || store.titles() != QStringList{title} || !store.compact()) return 7;
    TaskService service(store);
    TaskWindow window(service, store.titles());
    bindPreferences(window, store);
    AuditPanel audit(window);
    window.show();
    QApplication::processEvents();
    if (!window.compactBox->isChecked() || window.list->item(0)->text() != title) return 8;
    if (duplicateSummary({title, title}) != QStringLiteral("重复标题 1 项")) return 9;
    std::cout << "TASKBOOK_OK v" << TASKBOOK_RELEASE << std::endl;
    return 0;
}

"""

_ENTRY = r"""    const auto mode = app.arguments().value(1);
    if (mode == "--self-test") {
        if (!futureSchemaUntouched()) {
            std::cerr << "[FAIL] data: newer schema must be refused without modification" << std::endl;
            return 10;
        }
        QTemporaryDir home;
        return home.isValid() ? probe(mode, home.path()) : 2;
    }
    if (mode == "--seed-v1" || mode == "--verify-v2") {
        return probe(mode, app.arguments().value(2));
    }
    const auto folder = userFolder(QStandardPaths::writableLocation(QStandardPaths::AppLocalDataLocation));
"""


def add_upgrade(files):
    # S7–S12 keep their original constructor. Only the versioned project
    # wraps its existing CREATE TABLE statement in a guarded transaction.
    storage = files["src/task_storage.hpp"]
    start = storage.index("        QSqlQuery create(db_);")
    end = storage.index("\n    }", start) + 1
    files["src/task_storage.hpp"] = (storage[:start] + _CHECK_SCHEMA + storage[start:end]
                                     + _COMMIT_SCHEMA + storage[end:])
    main = files["src/desktop.cpp"]
    main = main.replace("int main(", _UPGRADE + "int main(")
    main = main.replace("    const auto folder = QStandardPaths::writableLocation(QStandardPaths::AppLocalDataLocation);\n", _ENTRY)
    main = main.replace("if (!store.ready()) {", "if (!store.ready() || !migrate(folder)) {")
    files["src/desktop.cpp"] = main
    files["CMakeLists.txt"] += CMAKE


def add_tools(files, program):
    script = Path(__file__).with_name("qt_deploy.py").read_text(encoding="utf-8")
    files["tools/package.py"] = script.replace('PROGRAM = "todo_desktop"', f'PROGRAM = "{program}"')
    files["tools/qt_paths.cpp"] = _PATHS
    files["CMakeLists.txt"] += TOOLS
