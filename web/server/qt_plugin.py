"""S11 adds a bundled, optional Qt plugin to the validated TaskBook desktop."""

OPTIONS = {
    11: {
        "fallback": ('return QStringLiteral("重复检查不可用");',
                     'return QStringLiteral("重复标题 0 项");'),
        "version": ('if (iid != QStringLiteral(TASKBOOK_DUPLICATE_IID)) return wrongVersion;',
                    'if (!iid.startsWith("org.cppapplab.TaskBook.DuplicateCounter/")) return wrongVersion;'),
        "invoke": ("const auto count = counter->countExtras(titles);",
                   "const auto count = counter->countExtras(titles.mid(1));"),
    },
}

TIPS = {
    11: {
        "fallback": ("区分缺失和零项", "移走插件后，程序还能证明列表里没有重复标题吗？给用户一个明确的降级提示。"),
        "version": ("核对接口版本", "同名接口的 0.9 和 1.0 可能有不同的方法。比较包含版本号的完整 IID。"),
        "invoke": ("传递完整快照", "插件自己跳过每组的第一项。试着传入两条相同标题，检查首行是否也参与了比较。"),
    },
}

TEMPLATE = r"""#pragma once

#include "duplicate_counter.hpp"
#include <QCoreApplication>
#include <QDir>
#include <QFileInfo>
#include <QJsonObject>
#include <QLibrary>
#include <QPluginLoader>

namespace duplicate_check {
inline QString unavailable() {
    // The user must know whether the check actually ran.
    __fallback__
}

// Only the fixed, bundled module is selectable in the application.
enum class Module {
    Bundled,
#ifdef TASKBOOK_PLUGIN_TEST
    Missing, Damaged, OldVersion, WrongType,
#endif
};

inline QString moduleName(Module module) {
    switch (module) {
    case Module::Bundled: return QStringLiteral("task_duplicates");
#ifdef TASKBOOK_PLUGIN_TEST
    case Module::Missing: return QStringLiteral("test_missing");
    case Module::Damaged: return QStringLiteral("test_damaged");
    case Module::OldVersion: return QStringLiteral("test_old");
    case Module::WrongType: return QStringLiteral("test_wrong_type");
#endif
    }
    return {};
}

inline QFileInfo moduleFile(Module module) {
    const QDir host(QCoreApplication::applicationDirPath());
    const QFileInfo folder(host.filePath(module == Module::Bundled ? "task_plugins" : "test_plugins"));
    if (!folder.isDir() || folder.isSymLink()) return {};
#ifdef Q_OS_WIN
    const auto suffix = QStringLiteral(".dll");
#else
    const auto suffix = QStringLiteral(".so");
#endif
    return QFileInfo(QDir(folder.absoluteFilePath()), moduleName(module) + suffix);
}

inline QString check(Module module, const QStringList& titles) {
    const auto file = moduleFile(module);
    if (!file.isFile() || file.isSymLink()) return unavailable();

    QPluginLoader loader(file.absoluteFilePath());
    loader.setLoadHints(QLibrary::LoadHints{});
    const auto iid = loader.metaData().value("IID").toString();
    if (iid.isEmpty()) return unavailable();
    const auto wrongVersion = QStringLiteral("重复检查版本不符");
    __version__

    auto* counter = qobject_cast<DuplicateCounter*>(loader.instance());
    if (!counter) {
        loader.unload();
        return unavailable();
    }
    // The returned number is a value. No plugin-owned object escapes.
    __invoke__
    loader.unload();
    if (count < 0 || count > qMax<qsizetype>(0, titles.size() - 1)) return unavailable();
    return QStringLiteral("重复标题 %1 项").arg(count);
}
} // namespace duplicate_check

inline QString duplicateSummary(const QStringList& titles) {
    return duplicate_check::check(duplicate_check::Module::Bundled, titles);
}
"""

FILES = {
    "src/duplicate_counter.hpp": r"""#pragma once

#include <QStringList>
#include <QtPlugin>

class DuplicateCounter {
public:
    virtual ~DuplicateCounter() = default;
    virtual qsizetype countExtras(const QStringList& titles) const = 0;
};

#define TASKBOOK_DUPLICATE_IID "org.cppapplab.TaskBook.DuplicateCounter/1.0"
Q_DECLARE_INTERFACE(DuplicateCounter, TASKBOOK_DUPLICATE_IID)
""",
    "plugins/duplicates.cpp": r"""#include "duplicate_counter.hpp"
#include <QObject>
#include <QSet>

class DuplicatePlugin final : public QObject, public DuplicateCounter {
    Q_OBJECT
    Q_PLUGIN_METADATA(IID TASKBOOK_DUPLICATE_IID)
    Q_INTERFACES(DuplicateCounter)
public:
    qsizetype countExtras(const QStringList& titles) const override {
        QSet<QString> seen;
        qsizetype extra = 0;
        for (const auto& title : titles) {
            const auto key = title.trimmed();
            if (seen.contains(key)) ++extra;
            else seen.insert(key);
        }
        return extra;
    }
};

#include "duplicates.moc"
""",
    "tests/incompatible.cpp": r"""#include "duplicate_counter.hpp"
#include <QObject>

// This fixture deliberately implements no DuplicateCounter interface.
class Incompatible final : public QObject {
    Q_OBJECT
#ifdef TASKBOOK_OLD_MODULE
    Q_PLUGIN_METADATA(IID "org.cppapplab.TaskBook.DuplicateCounter/0.9")
#else
    Q_PLUGIN_METADATA(IID TASKBOOK_DUPLICATE_IID)
#endif
};

#include "incompatible.moc"
""",
}

CMAKE = r"""
# Build a loadable module, not a linked dependency of the desktop executable.
set(host_dir "${CMAKE_CURRENT_BINARY_DIR}")
if(CMAKE_CONFIGURATION_TYPES)
    set(host_dir "${CMAKE_CURRENT_BINARY_DIR}/$<CONFIG>")
endif()
function(add_task_plugin name source directory)
    add_library(${name} MODULE ${source})
    target_include_directories(${name} PRIVATE src)
    target_link_libraries(${name} PRIVATE Qt6::Core)
    target_compile_features(${name} PRIVATE cxx_std_17)
    set_target_properties(${name} PROPERTIES AUTOMOC ON PREFIX ""
        LIBRARY_OUTPUT_DIRECTORY "${host_dir}/${directory}"
        RUNTIME_OUTPUT_DIRECTORY "${host_dir}/${directory}")
endfunction()

add_task_plugin(task_duplicates plugins/duplicates.cpp task_plugins)
add_dependencies(todo_desktop task_duplicates)
if(BUILD_TESTING)
    target_compile_definitions(desktop_test PRIVATE TASKBOOK_PLUGIN_TEST)
    add_task_plugin(test_old tests/incompatible.cpp test_plugins)
    target_compile_definitions(test_old PRIVATE TASKBOOK_OLD_MODULE)
    add_task_plugin(test_wrong_type tests/incompatible.cpp test_plugins)
    file(GENERATE OUTPUT "${host_dir}/test_plugins/test_damaged${CMAKE_SHARED_MODULE_SUFFIX}"
        CONTENT "Invalid module for the negative test")
    add_dependencies(desktop_test task_duplicates test_old test_wrong_type)
endif()
"""

TESTS = r"""
static int checkPlugin() {
    using duplicate_check::Module;
    using duplicate_check::moduleFile;
    const QStringList pair{QStringLiteral("归还图书"), QStringLiteral(" 归还图书 ")};
    const auto unavailable = QStringLiteral("重复检查不可用");
    CHECK(fixtures, !moduleFile(Module::Missing).exists());
    CHECK(fixtures, moduleFile(Module::Damaged).isFile());
    QPluginLoader wrongType(moduleFile(Module::WrongType).absoluteFilePath());
    CHECK(fixtures, wrongType.metaData().value("IID").toString() == QStringLiteral(TASKBOOK_DUPLICATE_IID));
    CHECK(fixtures, wrongType.instance() && !qobject_cast<DuplicateCounter*>(wrongType.instance()));
    wrongType.unload();
    CHECK(fallback, duplicate_check::check(Module::Missing, pair) == unavailable);
    CHECK(fallback, duplicate_check::check(Module::Damaged, pair) == unavailable);
    CHECK(version, duplicate_check::check(Module::OldVersion, pair) == QStringLiteral("重复检查版本不符"));
    CHECK(version, duplicate_check::check(Module::WrongType, pair) == unavailable);
    CHECK(invoke, duplicateSummary({}) == QStringLiteral("重复标题 0 项"));
    CHECK(invoke, duplicateSummary(pair) == QStringLiteral("重复标题 1 项"));
    const QStringList mixed{"A", " A ", "a", "A", "a b", "a  b", "a b"};
    CHECK(invoke, duplicateSummary(mixed) == QStringLiteral("重复标题 3 项"));
    CHECK(invoke, duplicateSummary({"A", "a"}) == QStringLiteral("重复标题 0 项"));
    return 0;
}

"""
