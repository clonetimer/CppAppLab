"""S7 and S8 share one header implementing the S3 task storage contract."""
from __future__ import annotations

from string import Template


OPTIONS = {
    7: {
        "bind": ('insert.bindValue(":title", text);',
                 'insert.bindValue(":title", text.trimmed());'),
        "exec": ("if (!insert.exec()) return saveFailed();",
                 "if (!insert.exec()) return db_.isOpen();"),
        "order": ('const bool ok = query.exec("SELECT title FROM tasks ORDER BY id ASC");',
                  'const bool ok = query.exec("SELECT title FROM tasks ORDER BY id DESC");'),
    },
    8: {
        "read": ('return settings.value("view/compact", false).toBool();',
                 'return !settings.value("view/compact", false).toBool();'),
        "write": ('settings.setValue("view/compact", enabled);',
                  'settings.setValue("window/compact", enabled);'),
        "log": ("if (!log.open(QIODevice::WriteOnly | QIODevice::Append)) return false;",
                "if (!log.open(QIODevice::WriteOnly | QIODevice::Truncate)) return false;"),
    },
}

TIPS = {
    7: {
        "bind": ("绑定标题", "S4 已校验标题。把原文绑定到 :title，保留两端空格，单引号也作为数据保存。"),
        "exec": ("写入结果", "数据库已打开时，写入仍可能被拒绝。让保存失败传回服务，保留输入供重试。"),
        "order": ("重启顺序", "新增两条任务后重启。先写入的任务 id 较小，应先出现在列表中。"),
    },
    8: {
        "read": ("读取偏好", "首次启动默认关闭紧凑模式。已有设置时，直接使用保存的布尔值。"),
        "write": ("保存偏好", "检查 settings.ini 的读写键是否一致。切换紧凑模式，关闭后重启验证。"),
        "log": ("追加日志", "连续两次保存失败，应留下两条记录。保留旧日志，只记录时间和事件名。"),
    },
}


_HEADER = Template(r"""#pragma once

#include "task_design.hpp"

#include <QDir>
#include <QSqlDatabase>
#include <QSqlError>
#include <QSqlQuery>
#include <QStringList>
#include <QUuid>
#include <QVariant>
${extra_headers}
class SqliteStore final : public ITaskStore {
public:
    explicit SqliteStore(const QString& folder)
        : folder_(folder), db_(QSqlDatabase::addDatabase("QSQLITE", connection_)) {
        if (folder_.isEmpty() || !QDir().mkpath(folder_)) return;
        db_.setDatabaseName(folder_ + "/tasks.sqlite");
        if (!db_.open()) return;
        QSqlQuery create(db_);
        ready_ = create.exec("CREATE TABLE IF NOT EXISTS tasks("
                             "id INTEGER PRIMARY KEY, title TEXT NOT NULL)");
    }

    SqliteStore(const SqliteStore&) = delete;
    SqliteStore& operator=(const SqliteStore&) = delete;

    ~SqliteStore() override {
        // All queries are local. Release the last handle before removing its name.
        db_.close();
        db_ = QSqlDatabase();
        QSqlDatabase::removeDatabase(connection_);
    }

    bool ready() const { return ready_; }

    bool save(const std::string& title) override {
        if (!ready_) return saveFailed();
        QSqlQuery insert(db_);
        if (!insert.prepare("INSERT INTO tasks(title) VALUES(:title)")) return saveFailed();
        const QString text = QString::fromStdString(title);  // UTF-8
        __bind__
        __exec__
        if (insert.numRowsAffected() != 1) return saveFailed();
        return true;
    }

    QStringList titles() {
        if (!ready_) return {};
        QSqlQuery query(db_);
        __order__
        QStringList rows;
        if (ok) {
            while (query.next()) rows.append(query.value(0).toString());
        }
        // An empty table is valid. Never display a partial result after a read error.
        if (!ok || query.lastError().isValid()) {
            ready_ = false;
            return {};
        }
        return rows;
    }
${settings}
private:
    bool saveFailed() const {
${log}        return false;
    }

    const QString folder_;
    const QString connection_ = QUuid::createUuid().toString();
    QSqlDatabase db_;
    bool ready_ = false;
};
""")

_EXTRA_HEADERS = """#include <QDateTime>
#include <QFile>
#include <QIODevice>
#include <QSettings>
"""

_SETTINGS = """
    bool compact() const {
        if (folder_.isEmpty()) return false;
        QSettings settings(folder_ + "/settings.ini", QSettings::IniFormat);
        __read__
    }

    bool setCompact(bool enabled) {
        if (folder_.isEmpty()) return false;
        QSettings settings(folder_ + "/settings.ini", QSettings::IniFormat);
        __write__
        settings.sync();
        return settings.status() == QSettings::NoError;
    }
"""

_LOG = r"""        if (folder_.isEmpty()) return false;
        QFile log(folder_ + "/events.log");
        __log__
        const QString time = QDateTime::currentDateTimeUtc().toString(Qt::ISODateWithMs);
        log.write((time + " SAVE_FAILED\n").toUtf8());
"""


def template(stage: int) -> str:
    """Expose only the current lesson's blanks in src/task_storage.hpp."""
    if stage == 7:
        return _HEADER.substitute(extra_headers="", settings="", log="")
    if stage == 8:
        source = _HEADER.substitute(extra_headers=_EXTRA_HEADERS, settings=_SETTINGS, log=_LOG)
        for key, (correct, _) in OPTIONS[7].items():
            source = source.replace(f"__{key}__", correct)
        return source
    raise ValueError("SQLite storage is introduced in S7 and extended in S8.")
