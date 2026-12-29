"""Independent S14 ReadLog project. Only validated integers enter generated code."""

OPTIONS = {
    14: {
        "parse": ("if (value > 100) return std::nullopt;", "if (value > 99) return std::nullopt;"),
        "limit": ("return value > kThreshold;", "return value > kThreshold - 1;"),
        "save": ("if (!insert.exec()) return false;", "if (!insert.exec()) return db_.isOpen();"),
    }
}

TIPS = {
    14: {
        "parse": ("读数范围", "0 和 100 都是有效读数。输入 99、100 和 101，在哪一步应拒绝记录？"),
        "limit": ("严格超限", "把阈值本身和比它大 1 的读数各记一次。只有后一条应算作超限。"),
        "save": ("保存结果", "即使连接仍在，写入也可能被拒绝。窗口需要知道本次插入是否成功。"),
    }
}

TEMPLATE = r"""#pragma once

#include "threshold.hpp"
#include <QDir>
#include <QList>
#include <QSqlDatabase>
#include <QSqlError>
#include <QSqlQuery>
#include <QUuid>
#include <QVariant>
#include <optional>

inline std::optional<int> parseReading(const QString& input) {
    const auto text = input.trimmed();
    if (text.isEmpty()) return std::nullopt;
    int value = 0;
    for (const auto digit : text) {
        if (digit < QLatin1Char('0') || digit > QLatin1Char('9')) return std::nullopt;
        value = value * 10 + (digit.unicode() - '0');
        __parse__
    }
    return value;
}

inline bool overLimit(int value) {
    __limit__
}

class ReadingStore final {
public:
    explicit ReadingStore(const QString& folder)
        : db_(QSqlDatabase::addDatabase("QSQLITE", name_)) {
        if (folder.isEmpty() || !QDir().mkpath(folder)) return;
        db_.setDatabaseName(folder + "/readings.sqlite");
        if (!db_.open()) return;
        QSqlQuery create(db_);
        ready_ = create.exec("CREATE TABLE IF NOT EXISTS readings ("
            "id INTEGER PRIMARY KEY, value INTEGER NOT NULL "
            "CHECK(typeof(value) = 'integer' AND value BETWEEN 0 AND 100))");
    }
    ReadingStore(const ReadingStore&) = delete;
    ReadingStore& operator=(const ReadingStore&) = delete;
    ~ReadingStore() {
        db_.close();
        db_ = QSqlDatabase();
        QSqlDatabase::removeDatabase(name_);
    }

    bool append(int value) {
        if (!ready_) return false;
        QSqlQuery insert(db_);
        if (!insert.prepare("INSERT INTO readings(value) VALUES(:value)")) return false;
        insert.bindValue(":value", value);
        __save__
        return insert.numRowsAffected() == 1;
    }

    bool readAll(QList<int>& result) const {
        if (!ready_) return false;
        QSqlQuery query(db_);
        if (!query.exec("SELECT value FROM readings ORDER BY id ASC")) return false;
        QList<int> values;
        while (query.next()) values.append(query.value(0).toInt());
        if (query.lastError().isValid()) return false;
        result = values;
        return true;
    }

private:
    const QString name_ = QUuid::createUuid().toString();
    QSqlDatabase db_;
    bool ready_ = false;
};
"""

_WINDOW = r"""#pragma once

#include "readings.hpp"
#include <QColor>
#include <QFontDatabase>
#include <QHBoxLayout>
#include <QHeaderView>
#include <QLabel>
#include <QLineEdit>
#include <QPushButton>
#include <QTableWidget>
#include <QVBoxLayout>

class ReadingWindow final : public QWidget {
public:
    QLineEdit* input = new QLineEdit(this);
    QPushButton* record = new QPushButton(QStringLiteral("记录"), this);
    QLabel* status = new QLabel(QStringLiteral("输入整数，按回车或点击“记录”"), this);
    QLabel* summary = new QLabel(this);
    QTableWidget* table = new QTableWidget(0, 3, this);

    ReadingWindow(ReadingStore& store, const QList<int>& initial) : store_(store) {
        setWindowTitle(QStringLiteral("实验读数簿 · ReadLog"));
        setObjectName("readLog");
        resize(570, 452);
        auto* page = new QVBoxLayout(this);
        page->setContentsMargins(26, 24, 26, 24);
        page->setSpacing(12);
        auto* heading = new QHBoxLayout;
        auto* title = new QLabel(QStringLiteral("实验读数簿"), this);
        title->setObjectName("title");
        heading->addWidget(title);
        heading->addStretch();
        auto* limit = new QLabel(QStringLiteral("阈值 %1").arg(kThreshold), this);
        limit->setObjectName("limit");
        heading->addWidget(limit);
        page->addLayout(heading);
        auto* form = new QHBoxLayout;
        input->setPlaceholderText(QStringLiteral("输入 0 至 100 的整数"));
        input->setAccessibleName(QStringLiteral("实验读数"));
        form->addWidget(input, 1);
        form->addWidget(record);
        page->addLayout(form);
        page->addWidget(status);
        page->addWidget(summary);
        table->setHorizontalHeaderLabels({QStringLiteral("序号"), QStringLiteral("读数"), QStringLiteral("判定")});
        table->setEditTriggers(QAbstractItemView::NoEditTriggers);
        table->setSelectionMode(QAbstractItemView::NoSelection);
        table->horizontalHeader()->setSectionResizeMode(QHeaderView::Stretch);
        table->verticalHeader()->hide();
        table->verticalHeader()->setDefaultSectionSize(37);
        table->setShowGrid(false);
        table->setAlternatingRowColors(true);
        page->addWidget(table, 1);
        for (const int value : initial) addRow(value);
        refreshSummary();
        connect(record, &QPushButton::clicked, this, &ReadingWindow::submit);
        connect(input, &QLineEdit::returnPressed, this, &ReadingWindow::submit);
        applyStyle();
        input->setFocus();
    }

private:
    ReadingStore& store_;
    int excess_ = 0;

    void addRow(int value) {
        const int row = table->rowCount();
        const bool high = overLimit(value);
        if (high) ++excess_;
        table->insertRow(row);
        table->setItem(row, 0, new QTableWidgetItem(QString::number(row + 1)));
        table->setItem(row, 1, new QTableWidgetItem(QString::number(value)));
        auto* label = new QTableWidgetItem(high ? QStringLiteral("超限") : QStringLiteral("未超限"));
        label->setForeground(QColor(high ? "#ae391c" : "#176759"));
        table->setItem(row, 2, label);
        for (int i = 0; i < 3; ++i) table->item(row, i)->setTextAlignment(Qt::AlignCenter);
    }

    void refreshSummary() {
        summary->setText(QStringLiteral("共 %1 条 · 超限 %2 条").arg(table->rowCount()).arg(excess_));
    }

    void submit() {
        const auto value = parseReading(input->text());
        if (!value) {
            status->setText(QStringLiteral("请输入 0 至 100 的整数"));
        } else if (!store_.append(*value)) {
            status->setText(QStringLiteral("保存失败，已保留输入，请重试"));
        } else {
            addRow(*value);
            refreshSummary();
            table->scrollToBottom();
            input->clear();
            status->setText(QStringLiteral("已保存"));
            status->setStyleSheet("color: #176759;");
            input->setFocus();
            return;
        }
        status->setStyleSheet("color: #ae391c;");
        input->setFocus();
    }

    void applyStyle() {
        QString familyRule;
#ifdef Q_OS_WIN
        static const QString font = []() -> QString {
            const auto folder = qEnvironmentVariable("WINDIR") + "/Fonts/";
            for (const auto* file : {"msyh.ttc", "simsun.ttc"}) {
                const int id = QFontDatabase::addApplicationFont(folder + file);
                if (id < 0) continue;
                const auto families = QFontDatabase::applicationFontFamilies(id);
                if (!families.isEmpty()) return families.first();
            }
            const auto installed = QFontDatabase::families();
            for (const auto* name : {"Microsoft YaHei", "Noto Sans CJK SC", "Noto Sans SC", "SimSun"}) {
                if (installed.contains(name, Qt::CaseInsensitive)) return name;
            }
            return {};
        }();
        if (!font.isEmpty()) familyRule = QStringLiteral("QWidget { font-family: '%1'; }").arg(font);
#endif
        setStyleSheet(familyRule + R"(
            QWidget#readLog { background: #f6f8fb; }
            QLabel { color: #405970; font-size: 14px; }
            QLabel#title { color: #112f47; font-size: 25px; font-weight: bold; }
            QLabel#limit { color: #065961; background: #dbefec; font-weight: bold;
                           padding: 4px 12px; border-radius: 12px; }
            QLineEdit, QPushButton { font-size: 16px; min-height: 40px; border-radius: 6px; }
            QLineEdit { color: #112f47; background: white; border: 1px solid #b1c5d5; padding: 0 12px; }
            QLineEdit:focus { border-color: #176e77; }
            QPushButton { background: #07676f; color: white; padding: 0 26px; font-weight: bold; }
            QPushButton:hover { background: #08515b; }
            QTableWidget { color: #18394d; font-size: 15px; background: white;
                           alternate-background-color: #f2f6fa; border: 1px solid #d8e3ed; }
            QHeaderView::section { background: #e4eef4; color: #365669; border: 0; padding: 7px; }
        )");
    }
};
"""

_MAIN = r"""#include "reading_window.hpp"
#include <QApplication>
#include <QMessageBox>
#include <QStandardPaths>
#include <QTemporaryDir>
#include <iostream>
#include <string>

static int selfTest() {
    QTemporaryDir scratch;
    if (!scratch.isValid()) return 1;
    {
        ReadingStore store(scratch.path());
        QList<int> empty;
        if (!store.readAll(empty) || !empty.isEmpty()) return 1;
        ReadingWindow window(store, empty);
        window.show();
        QApplication::processEvents();
        for (int value : {kThreshold, kThreshold + 1}) {
            window.input->setText(QString::number(value));
            window.record->click();
        }
        if (window.summary->text() != QStringLiteral("共 2 条 · 超限 1 条")) return 1;
    }
    ReadingStore reopened(scratch.path());
    QList<int> restored;
    if (!reopened.readAll(restored) || restored != QList<int>{kThreshold, kThreshold + 1}) return 1;
    ReadingWindow next(reopened, restored);
    next.show();
    QApplication::processEvents();
    if (next.summary->text() != QStringLiteral("共 2 条 · 超限 1 条")) return 1;
    std::cout << "READLOG_OK" << std::endl;
    return 0;
}

int main(int argc, char** argv) {
    const bool checking = argc == 2 && std::string(argv[1]) == "--self-test";
#ifdef Q_OS_LINUX
    if (checking && qEnvironmentVariableIsEmpty("QT_QPA_PLATFORM") &&
        qEnvironmentVariableIsEmpty("DISPLAY") && qEnvironmentVariableIsEmpty("WAYLAND_DISPLAY"))
        qputenv("QT_QPA_PLATFORM", "offscreen");
#endif
    QApplication app(argc, argv);
    app.setOrganizationName("CppAppLab");
    app.setApplicationName("ReadLog");
    if (checking) return selfTest();
    const auto folder = QStandardPaths::writableLocation(QStandardPaths::AppLocalDataLocation);
    ReadingStore store(folder);
    QList<int> initial;
    if (!store.readAll(initial)) {
        QMessageBox::critical(nullptr, QStringLiteral("读数簿无法打开"),
            QStringLiteral("请检查 SQLite 驱动和数据目录权限。数据目录为 %1").arg(folder));
        return 1;
    }
    ReadingWindow window(store, initial);
    window.setToolTip(QStringLiteral("数据目录 %1").arg(folder));
    window.show();
    return app.exec();
}
"""

_TESTS = r"""#include "reading_window.hpp"
#include <QApplication>
#include <QGlyphRun>
#include <QKeyEvent>
#include <QPixmap>
#include <QProcess>
#include <QTemporaryDir>
#include <QTextLayout>
#include <iostream>

#define CHECK(key, condition) do { if (!(condition)) { \
    std::cerr << "[FAIL] " #key ": " #condition << std::endl; return 1; } } while (false)

static int contracts() {
    CHECK(parse, parseReading("0") == 0 && parseReading(" 100 ") == 100);
    CHECK(parse, parseReading("007") == 7 && parseReading("99") == 99);
    for (const auto* text : {"", "  \t ", "-1", "+1", "1.0", "1 2", "5x", "101", "999999999999"})
        CHECK(parse, !parseReading(text));
    CHECK(limit, !overLimit(kThreshold - 1) && !overLimit(kThreshold));
    CHECK(limit, overLimit(kThreshold + 1) && overLimit(100));
    QTemporaryDir temp;
    CHECK(directory, temp.isValid());
    ReadingStore store(temp.path());
    QList<int> values;
    CHECK(database, store.readAll(values) && values.isEmpty());
    CHECK(save, store.append(0) && store.append(100));
    CHECK(save, !store.append(-1) && !store.append(101));
    CHECK(save, store.readAll(values) && values == (QList<int>{0, 100}));
    return 0;
}

// Fault injection is confined to the process's temporary database.
static bool rejectWrites(const QString& folder) {
    const auto name = QStringLiteral("reject-test");
    bool installed = false;
    {
        auto db = QSqlDatabase::addDatabase("QSQLITE", name);
        db.setDatabaseName(folder + "/readings.sqlite");
        installed = db.open() && QSqlQuery(db).exec(
            "CREATE TRIGGER deny BEFORE INSERT ON readings BEGIN SELECT RAISE(ABORT, 'test'); END");
        db.close();
    }
    QSqlDatabase::removeDatabase(name);
    return installed;
}

static bool hasGlyphs(const QFont& font) {
    QTextLayout layout(QStringLiteral("实验读数簿序号判定阈值记录条未超限输入整数"), font);
    layout.beginLayout();
    auto line = layout.createLine();
    if (line.isValid()) line.setLineWidth(4096);
    layout.endLayout();
    const auto runs = layout.glyphRuns();
    if (runs.isEmpty()) return false;
    for (const auto& run : runs) {
        if (run.glyphIndexes().contains(0)) return false;
    }
    return true;
}

static int reload(const QString& folder) {
    ReadingStore store(folder);
    QList<int> restored;
    CHECK(reload, store.readAll(restored) && restored == (QList<int>{0, kThreshold, 100}));
    ReadingWindow window(store, restored);
    window.show();
    QApplication::processEvents();
    CHECK(reload, window.table->rowCount() == 3);
    for (int i = 0; i < 3; ++i)
        CHECK(reload, window.table->item(i, 1)->text() == QString::number(restored.at(i)));
    CHECK(limit, window.table->item(1, 2)->text() == QStringLiteral("未超限"));
    CHECK(limit, window.table->item(2, 2)->text() == QStringLiteral("超限"));
    CHECK(limit, window.summary->text() == QStringLiteral("共 3 条 · 超限 1 条"));
    CHECK(font, hasGlyphs(window.table->font()) && hasGlyphs(window.summary->font()));
    CHECK(snapshot, window.grab().save("preview.png"));
    return 0;
}

// Replay the learner's two chosen readings in a separate, initially empty book.
static int checkScenario() {
    QTemporaryDir scratch;
    CHECK(directory, scratch.isValid());
    {
        ReadingStore store(scratch.path());
        QList<int> initial;
        CHECK(database, store.readAll(initial) && initial.isEmpty());
        ReadingWindow window(store, initial);
        window.show();
        QApplication::processEvents();
        for (int value : {kThreshold, kHigh}) {
            window.input->setText(QString::number(value));
            window.record->click();
            CHECK(parse, window.input->text().isEmpty());
        }
        CHECK(limit, window.summary->text() == QStringLiteral("共 2 条 · 超限 1 条"));
    }
    ReadingStore reopened(scratch.path());
    QList<int> restored;
    CHECK(save, reopened.readAll(restored) && restored == (QList<int>{kThreshold, kHigh}));
    ReadingWindow next(reopened, restored);
    next.show();
    QApplication::processEvents();
    CHECK(reload, next.table->rowCount() == 2);
    CHECK(reload, next.table->item(0, 1)->text() == QString::number(kThreshold));
    CHECK(reload, next.table->item(1, 1)->text() == QString::number(kHigh));
    CHECK(limit, next.table->item(0, 2)->text() == QStringLiteral("未超限"));
    CHECK(limit, next.table->item(1, 2)->text() == QStringLiteral("超限"));
    CHECK(limit, next.summary->text() == QStringLiteral("共 2 条 · 超限 1 条"));
    std::cout << "[PASS] readings " << kThreshold << ", " << kHigh << " restored, 1 over limit" << std::endl;
    return 0;
}

int main(int argc, char** argv) {
    QApplication app(argc, argv);
    const auto args = app.arguments();
    if (args.size() == 2 && args.at(1) == "--contracts") return contracts();
    if (args.size() == 3 && args.at(1) == "--reload") return reload(args.at(2));
    QTemporaryDir scratch;
    CHECK(directory, scratch.isValid());
    const auto folder = scratch.path() + QStringLiteral("/实验 读数");
    {
        ReadingStore store(folder);
        QList<int> stored;
        CHECK(database, store.readAll(stored) && stored.isEmpty());
        ReadingWindow window(store, stored);
        window.show();
        QApplication::processEvents();
        for (const auto* text : {"", "  ", "1.2", "101"}) {
            window.input->setText(text);
            window.record->click();
            CHECK(parse, window.table->rowCount() == 0);
            CHECK(parse, window.status->text().contains(QStringLiteral("整数")));
        }
        CHECK(parse, store.readAll(stored) && stored.isEmpty());
        window.input->setText("0");
        window.record->click();
        window.input->setText(QString::number(kThreshold));
        QKeyEvent down(QEvent::KeyPress, Qt::Key_Return, Qt::NoModifier);
        QKeyEvent up(QEvent::KeyRelease, Qt::Key_Return, Qt::NoModifier);
        QApplication::sendEvent(window.input, &down);
        QApplication::sendEvent(window.input, &up);
        CHECK(limit, window.summary->text() == QStringLiteral("共 2 条 · 超限 0 条"));
        window.input->setText("100");
        window.record->click();
        CHECK(parse, window.table->rowCount() == 3 && window.input->text().isEmpty());
        CHECK(limit, window.summary->text() == QStringLiteral("共 3 条 · 超限 1 条"));
        CHECK(database, rejectWrites(folder));
        window.input->setText(" 97 ");
        window.record->click();
        CHECK(save, window.input->text() == " 97 " && window.table->rowCount() == 3);
        CHECK(save, window.status->text().contains(QStringLiteral("保存失败")));
        CHECK(save, window.summary->text() == QStringLiteral("共 3 条 · 超限 1 条"));
        CHECK(save, store.readAll(stored) && stored == (QList<int>{0, kThreshold, 100}));
    }
    QProcess reader;
    reader.setProcessChannelMode(QProcess::ForwardedChannels);
    reader.start(app.applicationFilePath(), {"--reload", folder});
    CHECK(reload, reader.waitForFinished(15000));
    CHECK(reload, reader.exitStatus() == QProcess::NormalExit && reader.exitCode() == 0);
    return checkScenario();
}
"""

_CMAKE = """cmake_minimum_required(VERSION 3.18)
project(ReadLog LANGUAGES CXX)
find_package(Qt6 6.2 REQUIRED COMPONENTS Widgets Sql)

add_executable(readlog src/main.cpp)
target_compile_features(readlog PRIVATE cxx_std_17)
target_link_libraries(readlog PRIVATE Qt6::Widgets Qt6::Sql)
install(TARGETS readlog RUNTIME DESTINATION .)

include(CTest)
if(BUILD_TESTING)
    add_executable(desktop_test tests/desktop_test.cpp)
    target_include_directories(desktop_test PRIVATE src)
    target_compile_features(desktop_test PRIVATE cxx_std_17)
    target_link_libraries(desktop_test PRIVATE Qt6::Widgets Qt6::Sql)
    add_test(NAME readings.contracts COMMAND desktop_test --contracts)
    add_test(NAME desktop.s14 COMMAND desktop_test)
    set_tests_properties(readings.contracts desktop.s14 PROPERTIES
        ENVIRONMENT "QT_QPA_PLATFORM=offscreen" TIMEOUT 35)
endif()
"""


def files(threshold: int, high: int = 100) -> dict[str, str]:
    """The caller adds the checked readings.hpp, requirements and delivery tools."""
    if type(threshold) is not int or threshold not in (50, 80, 90):
        raise ValueError("请选择 50、80 或 90 作为超限阈值。")
    if type(high) is not int or not threshold < high <= 100:
        raise ValueError("验收读数必须是大于阈值且不超过 100 的整数。")
    return {
        "CMakeLists.txt": _CMAKE,
        "src/threshold.hpp": (f"#pragma once\n\ninline constexpr int kThreshold = {threshold};\n"
                              f"inline constexpr int kHigh = {high};\n"),
        "src/reading_window.hpp": _WINDOW,
        "src/main.cpp": _MAIN,
        "tests/desktop_test.cpp": _TESTS,
    }
