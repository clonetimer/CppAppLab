"""C++ entry points and CTest cases for the desktop exercises.

Keep test-only fault injection and sample data out of the SQLite user application.
"""
from __future__ import annotations

import qt_audit
import qt_chart
import qt_plugin

_MEMORY = """#include "task_window.hpp"
#include <QApplication>

int main(int argc, char** argv) {
    QApplication app(argc, argv);
    MemoryStore memory;
    TaskService service(memory);
    service.add("整理项目笔记");
    service.add("提交周报");
    QStringList titles;
    for (const auto& title : memory.titles()) titles.append(QString::fromStdString(title));
    TaskWindow window(service, titles);
    window.show();
    return app.exec();
}
"""

_DISK = """#include "task_storage.hpp"
#include "task_window.hpp"
#include <QApplication>
#include <QMessageBox>
#include <QStandardPaths>

int main(int argc, char** argv) {
    QApplication app(argc, argv);
    app.setOrganizationName("CppAppLab");
    app.setApplicationName("TaskBook");
    const auto folder = QStandardPaths::writableLocation(QStandardPaths::AppLocalDataLocation);
    SqliteStore store(folder);
    const auto titles = store.titles();
    if (!store.ready()) {
        QMessageBox::critical(nullptr, QStringLiteral("无法打开任务列表"),
            QStringLiteral("请检查 SQLite 驱动和目录权限。数据目录为 %1").arg(folder));
        return 1;
    }
    TaskService service(store);
    TaskWindow window(service, titles);
    window.setToolTip(QStringLiteral("数据目录 %1").arg(folder));
    window.show();
    return app.exec();
}
"""

_SETTINGS = """
inline void bindPreferences(TaskWindow& window, SqliteStore& store) {
    window.compactBox->setChecked(store.compact());
    QObject::connect(window.compactBox, &QCheckBox::toggled, &window, [&window, &store](bool enabled) {
        if (!store.setCompact(enabled)) {
            window.statusLabel->setText(QStringLiteral("设置未保存，本次会话仍可使用"));
        }
    });
}
"""

_COMMON = """#include "task_window.hpp"
#include <QApplication>
#include <QGlyphRun>
#include <QPixmap>
#include <QTextLayout>
#include <iostream>

#define CHECK(key, condition) do { if (!(condition)) { \\
    std::cerr << "[FAIL] " #key ": " #condition << std::endl; return 1; } } while (false)

static bool matches(TaskWindow& window, const QStringList& expected) {
    if (window.list->count() != expected.size()) return false;
    for (int i = 0; i < expected.size(); ++i) {
        if (window.list->item(i)->text() != expected.at(i)) return false;
    }
    return true;
}

static bool snapshot(TaskWindow& window) {
    window.show();
    QApplication::processEvents();
    // Inspect shaped glyphs, including Qt's font fallback, before saving a preview.
    const auto sample = QStringLiteral("我的任务项紧凑模式输入新任务归还图书整理项目笔记提交周报");
    for (const auto& font : {window.list->font(), window.countLabel->font()}) {
        QTextLayout layout(sample, font);
        layout.beginLayout();
        auto line = layout.createLine();
        if (line.isValid()) line.setLineWidth(4096);
        layout.endLayout();
        const auto runs = layout.glyphRuns();
        if (runs.isEmpty()) return false;
        for (const auto& run : runs) {
            if (run.glyphIndexes().contains(0)) {
                std::cerr << "[FAIL] font: " << font.family().toStdString() << std::endl;
                return false;
            }
        }
    }
    return window.grab().save("preview.png");
}

"""

_LIST_TEST = """int main(int argc, char** argv) {
    QApplication app(argc, argv);
    MemoryStore memory;
    TaskService service(memory);
    TaskWindow empty(service, {});
    CHECK(count, empty.countLabel->text() == QStringLiteral("0 项"));

    const QStringList titles{QStringLiteral("整理项目笔记"), QStringLiteral("提交周报")};
    for (const auto& title : titles) CHECK(service, service.add(title.toStdString()) == AddResult::Added);
    TaskWindow window(service, titles);
    CHECK(populate, matches(window, titles));
    CHECK(readonly, window.list->editTriggers() == QAbstractItemView::NoEditTriggers);
    CHECK(count, window.countLabel->text() == QStringLiteral("2 项"));
    CHECK(snapshot, snapshot(window));
    return 0;
}
"""

_ENTER = """#include <QKeyEvent>

static void pressEnter(TaskWindow& window) {
    QKeyEvent down(QEvent::KeyPress, Qt::Key_Return, Qt::NoModifier);
    QKeyEvent up(QEvent::KeyRelease, Qt::Key_Return, Qt::NoModifier);
    QApplication::sendEvent(window.input, &down);
    QApplication::sendEvent(window.input, &up);
}

"""

_INTERACTION_TEST = r"""class Reject final : public ITaskStore {
public:
    int calls = 0;
    bool save(const std::string&) override { ++calls; return false; }
};

int main(int argc, char** argv) {
    QApplication app(argc, argv);
    MemoryStore memory;
    TaskService service(memory);
    TaskWindow window(service, {});
    window.show();
    window.input->setText(QStringLiteral("整理项目笔记"));
    window.addButton->click();
    CHECK(click, window.list->count() == 1 && window.input->text().isEmpty());
    window.input->setText(QStringLiteral("提交周报"));
    pressEnter(window);
    CHECK(enter, memory.titles().size() == 2 && window.input->text().isEmpty());
    CHECK(enter, window.countLabel->text() == QStringLiteral("2 项"));
    CHECK(enter, matches(window, {QStringLiteral("整理项目笔记"), QStringLiteral("提交周报")}));
    CHECK(snapshot, snapshot(window));

    Reject reject;
    TaskService failing(reject);
    TaskWindow failure(failing, {});
    failure.input->setText("  \t ");
    failure.addButton->click();
    CHECK(commit, reject.calls == 0 && failure.statusLabel->text().contains(QStringLiteral("标题不能为空")));
    failure.input->setText("Read");
    failure.addButton->click();
    CHECK(commit, reject.calls == 1 && failure.input->text() == "Read");
    CHECK(commit, failure.list->count() == 0 && failure.statusLabel->text().contains(QStringLiteral("保存失败")));
    return 0;
}
"""

_SQL_SETUP = """#include "task_storage.hpp"
#include <QProcess>
#include <QTemporaryDir>

// This trigger exists only in the temporary test database.
static bool blockWrites(const QString& folder) {
    const auto name = QStringLiteral("test-trigger");
    bool ok = false;
    {
        auto db = QSqlDatabase::addDatabase("QSQLITE", name);
        db.setDatabaseName(folder + "/tasks.sqlite");
        ok = db.open() && QSqlQuery(db).exec(
            "CREATE TRIGGER deny BEFORE INSERT ON tasks BEGIN SELECT RAISE(ABORT, 'test'); END");
        db.close();
    }
    QSqlDatabase::removeDatabase(name);
    return ok;
}

int main(int argc, char** argv) {
    QApplication app(argc, argv);
    const QStringList titles{QStringLiteral("  归还图书 'A'  "), QStringLiteral("提交周报")};
    if (app.arguments().size() == 3 && app.arguments().at(1) == "--reload") {
        SqliteStore store(app.arguments().at(2));
        TaskService service(store);
        const auto loaded = store.titles();
        CHECK(reload, store.ready() && loaded.size() == 2);
        CHECK(bind, loaded.contains(titles.front()));
        CHECK(order, loaded == titles);
        TaskWindow window(service, loaded);
        CHECK(order, matches(window, titles));
"""

_SQL_FIRST = """        CHECK(snapshot, snapshot(window));
        return 0;
    }

    QTemporaryDir scratch;
    CHECK(directory, scratch.isValid());
    const auto folder = scratch.path() + QStringLiteral("/学员 数据");
    {
        SqliteStore store(folder);
        TaskService service(store);
        TaskWindow window(service, store.titles());
        CHECK(database, store.ready() && window.list->count() == 0);
"""

_SQL_TEST = """        window.input->setText(titles.front());
        window.addButton->click();
        window.input->setText(titles.back());
        pressEnter(window);
        CHECK(bind, matches(window, titles));
        window.input->setText("   ");
        window.addButton->click();
        CHECK(exec, matches(window, titles));
        CHECK(database, blockWrites(folder));
        window.input->setText("private-title");
        for (int i = 0; i < 2; ++i) {
            window.addButton->click();
            CHECK(exec, window.statusLabel->text().contains(QStringLiteral("保存失败")));
            CHECK(exec, window.input->text() == "private-title" && matches(window, titles));
        }
"""

_SQL_END = """    } // Destroy the original window, service and database connection before reopening.
    QProcess reader;
    reader.setProcessChannelMode(QProcess::ForwardedChannels);
    reader.start(app.applicationFilePath(), {"--reload", folder});
    CHECK(reload, reader.waitForFinished(15000));
    CHECK(reload, reader.exitStatus() == QProcess::NormalExit && reader.exitCode() == 0);
"""

_PREFERENCES = """        bindPreferences(window, store);
        CHECK(read, !window.compactBox->isChecked() && window.list->spacing() == 5);
        window.compactBox->click();
        CHECK(write, window.list->spacing() == 1);
"""

_RESTORED = """        bindPreferences(window, store);
        CHECK(write, window.compactBox->isChecked() && window.list->spacing() == 1);
"""

_LOG_TEST = """        QFile events(folder + "/events.log");
        CHECK(log, events.open(QIODevice::ReadOnly));
        const auto data = events.readAll();
        CHECK(log, data.count("SAVE_FAILED") == 2 && !data.contains("private-title"));
"""


def files(stage: int) -> dict[str, str]:
    if stage == 5:
        main, tests = _MEMORY, _COMMON + _LIST_TEST
    elif stage == 6:
        main, tests = _MEMORY, _COMMON + _ENTER + _INTERACTION_TEST
    elif 7 <= stage <= 11:
        main = _DISK
        tests = _COMMON + _ENTER + _SQL_SETUP
        if stage >= 8:
            main = main.replace("int main(", _SETTINGS + "\nint main(").replace(
                "    window.show();", "    bindPreferences(window, store);\n    window.show();")
            tests = tests.replace("// This trigger", _SETTINGS + "\n// This trigger") + _RESTORED
        tests += _SQL_FIRST + (_PREFERENCES if stage >= 8 else "") + _SQL_TEST
        tests += (_LOG_TEST if stage >= 8 else "") + _SQL_END
    else:
        raise ValueError("未知桌面课程。")
    if stage >= 9:
        header = '#include "audit_panel.hpp"\n'
        main = header + main.replace("    window.show();", "    AuditPanel audit(window);\n    window.show();")
        checks = qt_audit.tests(stage)
        execute = ""
        if stage >= 10:
            checks += qt_chart.TESTS
            execute += "    if (checkChart()) return 1;\n"
        if stage >= 11:
            checks += qt_plugin.TESTS
            execute += """    if (app.arguments().contains("--without-plugin")) {
        CHECK(missing, !duplicate_check::moduleFile(duplicate_check::Module::Bundled).exists());
        return checkAudit(false);
    }
    if (checkPlugin()) return 1;
"""
        # First keep the S8 temporary database and independent reload assertions.
        # Run the new checks once in the parent, not in the reload subprocess.
        tests = header + tests.replace("int main(", checks + "int main(")
        tests += execute + "    return checkAudit();\n}\n"
    elif stage >= 7:
        tests += "    return 0;\n}\n"
    return {"src/desktop.cpp": main, "tests/desktop_test.cpp": tests}


def cmake(stage: int) -> str:
    modules = "Widgets Sql" if stage >= 7 else "Widgets"
    links = "Qt6::Widgets Qt6::Sql" if stage >= 7 else "Qt6::Widgets"
    return f"""
find_package(Qt6 6.2 REQUIRED COMPONENTS {modules})
add_executable(todo_desktop src/desktop.cpp)
target_link_libraries(todo_desktop PRIVATE task_core {links})

if(BUILD_TESTING)
    add_executable(desktop_test tests/desktop_test.cpp)
    target_include_directories(desktop_test PRIVATE src)
    target_link_libraries(desktop_test PRIVATE task_core {links})
    add_test(NAME desktop.s{stage} COMMAND desktop_test)
    set_tests_properties(desktop.s{stage} PROPERTIES ENVIRONMENT "QT_QPA_PLATFORM=offscreen" TIMEOUT 35)
endif()
"""
