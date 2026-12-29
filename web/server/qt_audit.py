"""A cancellable snapshot audit shared by S9, S10 and S11."""
from string import Template

OPTIONS = {
    9: {
        "cancel": ("worker->requestInterruption();", "worker->quit();"),
        "poll": ("if (QThread::currentThread()->isInterruptionRequested()) return;",
                 "if (QThread::currentThread()->isFinished()) return;"),
        "launch": ("worker_->start();", "worker_->start(); worker_->wait();"),
    },
}

TIPS = {
    9: {
        "cancel": ("发出取消请求", "此线程运行循环，没有启动事件循环。怎样设置工作线程可以主动查询的中断标志？"),
        "poll": ("响应取消", "每完成一小段工作就检查中断标志。线程还在循环里时，isFinished() 能为真吗？"),
        "launch": ("让界面继续响应", "启动工作线程后，要让点击处理函数尽快返回。立即等待线程结束时，谁来处理取消按钮？"),
    },
}

_PANEL = Template(r"""#pragma once

#include "task_window.hpp"
${headers}#include <QProgressBar>
#include <QThread>

// This worker has no event loop. The cancellation request is cooperative.
inline void requestStop(QThread* worker) {
    __cancel__
}

class AuditPanel final : public QWidget {
public:
    QPushButton* startButton = new QPushButton(QStringLiteral("检查标题"), this);
    QPushButton* cancelButton = new QPushButton(QStringLiteral("取消"), this);
    QProgressBar* progress = new QProgressBar(this);
    QLabel* state = new QLabel(QStringLiteral("准备检查"), this);
$controls
    explicit AuditPanel(TaskWindow& window) : QWidget(&window), list_(window.list) {
        window.layout()->addWidget(this);
        window.resize(620, $height);
        auto* layout = new QVBoxLayout(this);
        layout->setContentsMargins(0, 0, 0, 0);
        layout->setSpacing(8);
        auto* actions = new QHBoxLayout;
        actions->addWidget(startButton);
        actions->addWidget(cancelButton);
        actions->addWidget(progress, 1);
        cancelButton->setEnabled(false);
        progress->setMinimumWidth(36);
        progress->setTextVisible(false);
        progress->setRange(0, 1);
        progress->setValue(0);
        progress->setAccessibleName(QStringLiteral("已检查标题数"));
        setStyleSheet(R"(
            QPushButton { min-height: 34px; padding: 0 14px; font-size: 14px; }
            QPushButton:disabled { color: #53657c; background: #e2e9f3; }
            QProgressBar { background: #dce5f3; border: 0; border-radius: 4px; max-height: 8px; }
            QProgressBar::chunk { background: #19795f; border-radius: 4px; }
        )");
        layout->addLayout(actions);
        auto* notes = new QHBoxLayout;
        notes->addWidget(state);
        notes->addStretch();
$result        layout->addLayout(notes);
$plot        connect(startButton, &QPushButton::clicked, this, [this] { start(); });
        connect(cancelButton, &QPushButton::clicked, this, [this] {
            // The work can be over while its completion is still in the GUI queue.
            if (!running() || progress->value() == progress->maximum()) return;
            cancelButton->setEnabled(false);
            state->setText(QStringLiteral("正在取消…"));
            requestStop(worker_);
        });
    }

    ~AuditPanel() override {
        // No queued callback may outlive the widget. The worker never waits for the GUI.
        if (worker_) {
            worker_->requestInterruption();
            worker_->wait();
        }
    }

    bool busy() const { return worker_ != nullptr; }
    bool running() const { return worker_ && worker_->isRunning(); }

private:
    QListWidget* list_;
    QThread* worker_ = nullptr;

    void start() {
        if (busy()) return;
        // Widgets and the SQLite connection stay on the GUI thread.
        QStringList titles;
        for (int i = 0; i < list_->count(); ++i) titles.append(list_->item(i)->text());
$clear        const int total = int(titles.size());
        progress->setRange(0, qMax(1, total));
        progress->setValue(0);
        if (titles.isEmpty()) {
            state->setText(QStringLiteral("先添加一条任务"));
            return;
        }
        startButton->setEnabled(false);
        cancelButton->setEnabled(true);
        state->setText(QStringLiteral("正在检查 0 / %1").arg(total));

        worker_ = QThread::create([this, titles, total] {
            int done = 0;
            for (const auto& title : titles) {
                // Artificial pacing for the lesson. Check again between short slices.
                for (int tick = 0; tick < qBound(1, 240 / total, 16); ++tick) {
                    QThread::msleep(10);
                    __poll__
                }
                const int units = int(title.trimmed().size());
                ++done;
                QMetaObject::invokeMethod(this, [this, done, units, total] {
                    if (cancelButton->isEnabled()) {
                        state->setText(QStringLiteral("正在检查 %1 / %2 · 长度 %3").arg(done).arg(total).arg(units));
                    }
                    if (done == total) cancelButton->setEnabled(false);
$sample                    progress->setValue(done);
                }, Qt::QueuedConnection);
            }
        });
        worker_->setParent(this);
        connect(worker_, &QThread::finished, this, [this, titles, total] {
            worker_->wait();  // Cleanup only after the finished notification.
            worker_->deleteLater();
            worker_ = nullptr;
            const int done = progress->value();
            const bool complete = done == total;
            state->setText((complete ? QStringLiteral("已完成 %1 / %2") : QStringLiteral("已取消 %1 / %2"))
                               .arg(done).arg(total));
$summary            cancelButton->setEnabled(false);
            startButton->setEnabled(true);
        }, Qt::QueuedConnection);
        __launch__
    }
};
""")


def template(stage: int) -> str:
    chart = stage >= 10
    plugin = stage >= 11
    return _PANEL.substitute(
        headers=('#include "length_chart.hpp"\n' if chart else "") +
                ('#include "duplicate_check.hpp"\n' if plugin else ""),
        controls=('    LengthChart* chart = new LengthChart(this);\n' if chart else "") +
                 ('    QLabel* duplicates = new QLabel(this);\n' if plugin else ""),
        height=680 if chart else 536,
        result='        notes->addWidget(duplicates);\n' if plugin else "",
        plot='        layout->addWidget(chart);\n' if chart else "",
        clear=('        chart->clearSamples();\n' if chart else "") +
              ('        duplicates->clear();\n' if plugin else ""),
        sample='                    chart->appendSample(units);\n' if chart else "",
        summary='            if (complete) duplicates->setText(duplicateSummary(titles));\n' if plugin else "",
    )


_TESTS = Template(r"""#include <QElapsedTimer>
#include <QEventLoop>
#include <QSemaphore>
#include <QTimer>
#include <memory>

template<class Predicate>
static bool spinUntil(Predicate ready, int timeout = 7000) {
    QElapsedTimer timer;
    timer.start();
    while (!ready() && timer.elapsed() < timeout) {
        QApplication::processEvents(QEventLoop::AllEvents, 20);
        QThread::msleep(2);
    }
    return ready();
}

static int checkAudit($parameter) {
    // A barrier isolates the request from the worker loop and avoids a timing guess.
    QSemaphore ready, proceed;
    bool requested = false;
    std::unique_ptr<QThread> probe(QThread::create([&] {
        ready.release();
        if (proceed.tryAcquire(1, 4000)) requested = QThread::currentThread()->isInterruptionRequested();
    }));
    probe->start();
    const bool started = ready.tryAcquire(1, 4000);
    requestStop(probe.get());
    proceed.release();
    probe->wait();
    CHECK(cancel, started && requested);

    MemoryStore memory;
    TaskService service(memory);
    TaskWindow window(service, {});
    AuditPanel panel(window);
    window.show();
    panel.startButton->click();
    CHECK(empty, !panel.busy() && panel.state->text().contains(QStringLiteral("先添加")));
    const QStringList titles{QStringLiteral("整理项目笔记"), QStringLiteral("提交周报"),
        QStringLiteral("  读书  "), QStringLiteral("归还图书"), QStringLiteral("整理项目笔记"),
        QStringLiteral("回顾本周进展并安排下周计划"), QStringLiteral("A📘")};
    for (const auto& title : titles) {
        window.input->setText(title);
        window.addButton->click();
    }
    CHECK(setup, matches(window, titles));
    panel.startButton->click();
    CHECK(launch, panel.running() && !panel.startButton->isEnabled() && panel.cancelButton->isEnabled());
    bool responsive = false;
    QTimer::singleShot(0, &panel, [&] {
        window.input->setText(QStringLiteral("读书"));
        window.addButton->click();
        responsive = panel.running() && window.list->count() == 8 && panel.progress->maximum() == 7;
    });
    CHECK(launch, spinUntil([&] { return responsive && panel.progress->value() >= 1; }));
$live    panel.cancelButton->click();
    CHECK(poll, spinUntil([&] { return !panel.busy(); }));
    CHECK(poll, panel.state->text().contains(QStringLiteral("已取消")) && panel.progress->value() < 7);
$cancel    CHECK(reset, panel.startButton->isEnabled() && !panel.cancelButton->isEnabled());
    panel.startButton->click();
    CHECK(reset, panel.progress->value() == 0 && panel.progress->maximum() == 8);
$reset    CHECK(restart, spinUntil([&] { return !panel.busy(); }) && panel.progress->value() == 8);
    CHECK(restart, panel.state->text() == QStringLiteral("已完成 8 / 8") && memory.titles().size() == 8);
$complete    window.list->scrollToTop();
    CHECK(snapshot, snapshot(window));

    // Hold GUI events until the last result and finished signal are already queued.
    {
        TaskWindow one(service, {titles.first()});
        AuditPanel pending(one);
        pending.startButton->click();
        QElapsedTimer timer;
        timer.start();
        while (pending.running() && timer.elapsed() < 4000) QThread::msleep(2);
        CHECK(late, !pending.running() && pending.busy());
        const auto before = pending.state->text();
        pending.cancelButton->click();
        CHECK(late, pending.state->text() == before);
        CHECK(late, spinUntil([&] { return !pending.busy(); }));
        CHECK(late, pending.state->text() == QStringLiteral("已完成 1 / 1"));
    }

    // Destruction with a live worker must neither deadlock nor deliver a stale callback.
    {
        TaskWindow closing(service, titles);
        AuditPanel active(closing);
        active.startButton->click();
        CHECK(launch, active.running());
        closing.close();
    }
    QApplication::processEvents();
    return 0;
}

""")


def tests(stage: int) -> str:
    chart = stage >= 10
    plugin = stage >= 11
    return _TESTS.substitute(
        parameter="bool bundled = true" if plugin else "",
        live=('    CHECK(live, panel.chart->samples().size() == panel.progress->value());\n' if chart else ""),
        cancel=('    CHECK(retain, panel.chart->samples().size() == panel.progress->value());\n' if chart else "") +
               ('    CHECK(invoke, panel.duplicates->text().isEmpty());\n' if plugin else ""),
        reset='    CHECK(reset, panel.chart->samples().isEmpty());\n' if chart else "",
        complete=('''    QList<int> expected;
    for (const auto& title : titles) expected.append(int(title.trimmed().size()));
    expected.append(2);
    CHECK(samples, panel.chart->samples() == expected && expected.at(6) == 3);
''' if chart else "") +
                 ('    CHECK(invoke, panel.duplicates->text() == (bundled ? QStringLiteral("重复标题 2 项")\n'
                  '                                                    : QStringLiteral("重复检查不可用")));\n' if plugin else ""),
    )
