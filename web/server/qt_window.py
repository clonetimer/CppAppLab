"""Qt 6 task window shared by the S5–S8 project exports and native tests."""
from __future__ import annotations

from string import Template


OPTIONS = {
    5: {
        "populate": ("list->addItems(initial);", "list->addItems(initial.mid(1));"),
        "readonly": ("list->setEditTriggers(QAbstractItemView::NoEditTriggers);",
                     "list->setEditTriggers(QAbstractItemView::DoubleClicked);"),
        "count": ("const int total = list->count();", "const int total = list->count() + 1;"),
    },
    6: {
        "click": ("connect(addButton, &QPushButton::clicked, this, &TaskWindow::addTask);",
                  "connect(addButton, &QPushButton::pressed, this, [this] { input->setFocus(); });"),
        "enter": ("connect(input, &QLineEdit::returnPressed, this, &TaskWindow::addTask);",
                  "connect(input, &QLineEdit::returnPressed, this, [this] { input->setFocus(); });"),
        "commit": ("if (result == AddResult::Added) {", "if (result != AddResult::InvalidTitle) {"),
    },
}

TIPS = {
    5: {
        "populate": ("装入任务", "传入三条不同的标题。第一条出现了吗？再核对顺序。"),
        "readonly": ("只读列表", "双击标题时，窗口应允许选中这一行，但不能直接改写它。"),
        "count": ("统计条数", "先传入空列表，再传入两条任务。每次核对数字与实际行数。"),
    },
    6: {
        "click": ("点击添加", "点击按钮后检查列表和输入框。仅把光标移回输入框会调用服务吗？"),
        "enter": ("回车提交", "只用键盘添加第二条任务。让输入框和按钮共用同一个处理函数。"),
        "commit": ("确认写入", "让存储拒绝一次有效标题。只有服务确认成功，才能清空输入并更新列表。"),
    },
}


_WINDOW = Template("""#pragma once

#include "task_design.hpp"

#include <QFontDatabase>
#include <QHBoxLayout>
#include <QLabel>
#include <QListWidget>
#include <QStringList>
#include <QVBoxLayout>
#include <QWidget>
$includes
class TaskWindow final : public QWidget {
public:
    QListWidget* list = new QListWidget(this);
    QLabel* countLabel = new QLabel(this);
$controls
    TaskWindow(TaskService& service, const QStringList& initial) : service_(service) {
        setWindowTitle(QStringLiteral("我的任务 · TaskBook"));
        setObjectName("taskWindow");
        resize(620, $height);
        setMinimumSize(380, 300);
        auto* page = new QVBoxLayout(this);
        page->setContentsMargins(28, 24, 28, 26);
        page->setSpacing(12);

        auto* heading = new QHBoxLayout;
        auto* title = new QLabel(QStringLiteral("我的任务"), this);
        title->setObjectName("title");
        countLabel->setObjectName("count");
        heading->setSpacing(12);
        heading->addWidget(title);
        heading->addWidget(countLabel, 0, Qt::AlignVCenter);
        heading->addStretch();
$mode        page->addLayout(heading);

$form        list->setAccessibleName(QStringLiteral("任务列表"));
        list->setSpacing(5);
        list->setHorizontalScrollBarPolicy(Qt::ScrollBarAlwaysOff);
        __populate__
        __readonly__
        // 编辑既需要视图允许触发，也需要行本身允许修改。
        if (list->editTriggers() != QAbstractItemView::NoEditTriggers) {
            for (int row = 0; row < list->count(); ++row) {
                auto* item = list->item(row);
                item->setFlags(item->flags() | Qt::ItemIsEditable);
            }
        }
        page->addWidget(list, 1);
        updateCount();
$connections        applyStyle();
    }

private:
    TaskService& service_;  // 调用者负责让服务在窗口关闭前始终有效。

    void updateCount() {
        __count__
        countLabel->setText(QStringLiteral("%1 项").arg(total));
    }
$add_task
    void applyStyle() {
        QString familyRule;
#ifdef Q_OS_WIN
        // The offscreen platform may not enumerate Windows font collections.
        static const QString family = []() -> QString {
            const auto fonts = qEnvironmentVariable("WINDIR") + "/Fonts/";
            for (const auto* file : {"msyh.ttc", "simsun.ttc"}) {
                const int id = QFontDatabase::addApplicationFont(fonts + file);
                if (id < 0) continue;
                const auto names = QFontDatabase::applicationFontFamilies(id);
                if (!names.isEmpty()) return names.first();
            }
            const auto installed = QFontDatabase::families();
            for (const auto* name : {"Microsoft YaHei", "Noto Sans CJK SC", "Noto Sans SC", "SimSun"}) {
                if (installed.contains(name, Qt::CaseInsensitive)) return name;
            }
            return {};
        }();
        if (!family.isEmpty()) familyRule = QStringLiteral("QWidget { font-family: '%1'; }").arg(family);
#endif
        setStyleSheet(familyRule + R"(
            QWidget#taskWindow { background: #f4f7fc; }
            QLabel, QCheckBox { color: #52647d; font-size: 14px; }
            QLabel#title { color: #182e50; font-size: 26px; font-weight: bold; }
            QLabel#count { color: #194c9f; background: #dfeafe; border-radius: 12px;
                           font-weight: bold; padding: 3px 11px; }
            QListWidget { background: white; color: #1d324f; font-size: 16px;
                          border: 1px solid #d5dfed; border-radius: 12px; padding: 6px; }
            QListWidget::item { background: #f4f7fc; border-left: 3px solid #91b4ed;
                                border-radius: 5px; padding: 10px 13px; }
            QListWidget::item:hover { background: #ebf1fb; }
            QListWidget::item:selected { background: #dbe9ff; border-color: #245bb8;
                                         color: #173d79; }
$form_style        )");
    }
};
""")

_FORM = """        auto* entry = new QHBoxLayout;
        input->setAccessibleName(QStringLiteral("任务标题"));
        input->setPlaceholderText(QStringLiteral("输入新任务，例如归还图书"));
        addButton->setCursor(Qt::PointingHandCursor);
        entry->addWidget(input, 1);
        entry->addWidget(addButton);
        page->addLayout(entry);
        statusLabel->setText(QStringLiteral("按回车或点击“添加”提交任务"));
        page->addWidget(statusLabel);
        input->setFocus();

"""

_ADD_TASK = """
    void addTask() {
        const QString title = input->text();
        const AddResult result = service_.add(title.toStdString());
        __commit__
            list->addItem(title);
            list->scrollToBottom();
            updateCount();
            input->clear();
            statusLabel->setStyleSheet("color: #176b43;");
            statusLabel->setText(QStringLiteral("已添加"));
        } else {
            statusLabel->setStyleSheet("color: #ad321c;");
            statusLabel->setText(result == AddResult::InvalidTitle
                ? QStringLiteral("标题不能为空，请输入任务内容")
                : QStringLiteral("保存失败，已保留输入，请重试"));
        }
        input->setFocus();
    }
"""

_FORM_STYLE = """            QLineEdit, QPushButton { font-size: 16px; border-radius: 8px; min-height: 42px; }
            QLineEdit { background: white; color: #1d324f; padding: 0 12px;
                        border: 1px solid #b9c9de; selection-background-color: #245bb8; }
            QLineEdit:focus { border: 2px solid #3970c7; padding: 0 11px; }
            QPushButton { color: white; background: #245bb8; font-weight: bold; padding: 0 24px; }
            QPushButton:hover, QPushButton:focus { background: #194c9f; }
            QPushButton:pressed { background: #143e81; }
"""


def template(stage: int) -> str:
    """Each new lesson retains the checked implementation of preceding lessons."""
    if stage not in (5, 6, 7, 8):
        raise ValueError("任务窗口仅用于 S5–S8。")
    includes = controls = connections = ""
    mode = '        heading->addWidget(new QLabel(QStringLiteral("只读示例"), this));\n'
    if stage >= 6:
        includes = "#include <QLineEdit>\n#include <QPushButton>\n"
        controls = """    QLineEdit* input = new QLineEdit(this);
    QPushButton* addButton = new QPushButton(QStringLiteral("添加"), this);
    QLabel* statusLabel = new QLabel(this);
"""
        connections = "        __click__\n        __enter__\n"
        storage = "仅本次运行" if stage == 6 else "本机存储"
        mode = f'        heading->addWidget(new QLabel(QStringLiteral("{storage}"), this));\n'
    if stage == 8:
        includes += "#include <QCheckBox>\n"
        controls += '    QCheckBox* compactBox = new QCheckBox(QStringLiteral("紧凑模式"), this);\n'
        mode = "        heading->addWidget(compactBox);\n"
        connections += """        connect(compactBox, &QCheckBox::toggled, this, [this](bool compact) {
            list->setSpacing(compact ? 1 : 5);
        });
"""
    source = _WINDOW.substitute(
        includes=includes, controls=controls, mode=mode, connections=connections,
        height=435 if stage >= 6 else 350, form=_FORM if stage >= 6 else "",
        add_task=_ADD_TASK if stage >= 6 else "", form_style=_FORM_STYLE if stage >= 6 else "",
    )
    for earlier, slots in OPTIONS.items():
        if earlier < stage:
            for key, choices in slots.items():
                source = source.replace(f"__{key}__", choices[0])
    return source
