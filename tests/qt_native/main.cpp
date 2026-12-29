// Check the native window platform and SQL plugin separately from the offscreen exercises.
#include <QApplication>
#include <QLabel>
#include <QSqlDatabase>
#include <QSqlError>
#include <QSqlQuery>
#include <QTimer>
#include <QWindow>
#include <iostream>

int main(int argc, char** argv) {
    QApplication app(argc, argv);
    const auto platform = QApplication::platformName();
    std::cout << "Qt " << qVersion() << " platform " << platform.toStdString() << std::endl;
#ifdef Q_OS_WIN
    if (platform != "windows") return 2;
#else
    if (platform != "xcb") return 2;
#endif
    auto database = QSqlDatabase::addDatabase("QSQLITE");
    database.setDatabaseName(":memory:");
    if (!database.open()) {
        std::cerr << database.lastError().text().toStdString() << std::endl;
        return 3;
    }
    QSqlQuery query(database);
    if (!query.exec("SELECT 42") || !query.next() || query.value(0).toInt() != 42) return 4;
    QLabel label(QStringLiteral("CppAppLab · Qt Widgets"));
    label.resize(320, 100);
    label.show();
    QTimer::singleShot(400, [&] {
        app.exit(label.windowHandle() && label.windowHandle()->isVisible() && !label.grab().isNull() ? 0 : 5);
    });
    return app.exec();
}
