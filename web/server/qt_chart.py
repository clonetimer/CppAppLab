"""S10 adds a bounded live chart to the S9 task audit. Uses Qt Widgets only."""

OPTIONS = {
    10: {
        "retain": ("if (values_.size() > capacity) values_.removeFirst();",
                   "if (values_.size() > capacity) values_.removeLast();"),
        "ratio": ("const qreal ratio = qreal(units) / ceiling;",
                  "const qreal ratio = units / ceiling;"),
        "project": ("const qreal y = plot.bottom() - ratio * plot.height();",
                    "const qreal y = plot.top() + ratio * plot.height();"),
    },
}

TIPS = {
    10: {
        "retain": ("保留最新样本", "依次加入 1 到 13。窗口只能保留 12 个点，最左侧应为 2，最右侧应为 13。"),
        "ratio": ("计算比例", "当长度是 2、上界是 8 时，比例应为 0.25。两个整数相除后再转小数还来得及吗？"),
        "project": ("映射纵坐标", "Qt 绘图坐标向下增大。长度为 0 时点在底边，最大值在顶边。"),
    },
}

TEMPLATE = r"""#pragma once

#include <QFontMetrics>
#include <QList>
#include <QPainter>
#include <QSizePolicy>
#include <QWidget>

class LengthChart final : public QWidget {
public:
    explicit LengthChart(QWidget* parent = nullptr) : QWidget(parent) {
        setMinimumHeight(124);
        setSizePolicy(QSizePolicy::Expanding, QSizePolicy::Fixed);
        setAccessibleName(QStringLiteral("最近十二项任务的标题长度"));
    }

    QSize sizeHint() const override { return {320, 136}; }

    // Only the GUI thread changes this list. No title text enters the chart.
    void appendSample(int units) {
        ++total_;
        values_.append(qMax(0, units));
        __retain__
        update();
    }

    void clearSamples() {
        values_.clear();
        total_ = 0;
        update();
    }

    const auto& samples() const { return values_; }

    // Map the current window to logical pixels again whenever the widget resizes.
    QList<QPointF> points(const QRectF& plot) const {
        QList<QPointF> result;
        const int ceiling = upperBound();
        const int count = int(values_.size());
        for (int i = 0; i < count; ++i) {
            const qreal x = count == 1 ? plot.center().x()
                : plot.left() + i * plot.width() / (count - 1);
            const int units = values_.at(i);
            __ratio__
            __project__
            result.append(QPointF(x, y));
        }
        return result;
    }

protected:
    void paintEvent(QPaintEvent*) override {
        QPainter painter(this);
        painter.setRenderHint(QPainter::Antialiasing);
        painter.setBrush(Qt::white);
        painter.setPen(QColor(213, 223, 237));
        painter.drawRoundedRect(QRectF(rect()).adjusted(1, 1, -1, -1), 9, 9);

        auto labelFont = font();
        labelFont.setPixelSize(13);
        painter.setFont(labelFont);
        const QFontMetrics metrics(labelFont);
        const auto label = QStringLiteral("标题长度 · UTF-16");
        const int available = qMax(0, width() - 24);
        painter.setPen(QColor(29, 50, 79));
        painter.drawText(QRect(12, 5, available, 22), Qt::AlignVCenter | Qt::AlignLeft,
                         metrics.elidedText(label, Qt::ElideRight, available));
        if (values_.isEmpty()) {
            painter.setPen(QColor(82, 100, 125));
            painter.drawText(rect(), Qt::AlignCenter, QStringLiteral("等待检查结果"));
            return;
        }

        const auto latest = QStringLiteral("最新 %1").arg(values_.last());
        const QColor blue(36, 91, 184);
        if (metrics.horizontalAdvance(label + latest) + 12 <= available) {
            painter.setPen(blue);
            painter.drawText(QRect(12, 5, available, 22), Qt::AlignVCenter | Qt::AlignRight, latest);
        }

        const auto top = QString::number(upperBound());
        const int left = metrics.horizontalAdvance(top) + 20;
        if (width() < left + 54) return;
        const QRectF plot(left, 39, width() - left - 24, height() - 69);
        for (const auto y : {plot.top(), plot.bottom()}) {
            painter.setPen(QColor(218, 228, 241));
            painter.drawLine(QPointF(plot.left(), y), QPointF(plot.right(), y));
            painter.setPen(QColor(82, 100, 125));
            painter.drawText(QRectF(4, y - 10, left - 12, 20), Qt::AlignRight | Qt::AlignVCenter,
                             y == plot.top() ? top : QStringLiteral("0"));
        }

        // Number the tasks in the original snapshot, even after the window slides.
        const QRectF axis(plot.left() - 7, plot.bottom() + 4, plot.width() + 14, 20);
        const auto first = QString::number(total_ - values_.size() + 1);
        const auto last = QString::number(total_);
        if (values_.size() == 1 || metrics.horizontalAdvance(first + last) + 12 > axis.width()) {
            painter.drawText(axis, Qt::AlignCenter, QStringLiteral("第 %1 项").arg(last));
        } else {
            painter.drawText(axis, Qt::AlignLeft | Qt::AlignVCenter, first);
            painter.drawText(axis, Qt::AlignRight | Qt::AlignVCenter, last);
            const auto caption = QStringLiteral("任务序号");
            if (metrics.horizontalAdvance(caption) + 2 * metrics.horizontalAdvance(last) + 20 < axis.width())
                painter.drawText(axis, Qt::AlignCenter, caption);
        }

        const auto series = points(plot);
        painter.setPen(QPen(blue, 2.5));
        if (series.size() > 1) painter.drawPolyline(series.constData(), int(series.size()));
        painter.setPen(Qt::NoPen);
        painter.setBrush(blue);
        for (const auto& point : series) painter.drawEllipse(point, 3.0, 3.0);
        painter.drawEllipse(series.last(), 4.5, 4.5);
    }

private:
    static constexpr int capacity = 12;
    QList<int> values_;
    qint64 total_ = 0;

    int upperBound() const {
        int peak = 1;  // Empty and all-zero series have a valid denominator.
        for (int units : values_) peak = qMax(peak, units);
        return peak;
    }
};
"""

TESTS = r"""#include <QImage>
#include <QPixmap>
#include <limits>

static int checkChart() {
    LengthChart chart;
    chart.resize(260, 136);
    const QRectF plot(20, 10, 200, 80);
    CHECK(retain, chart.points(plot).isEmpty());
    for (int i = 1; i <= 13; ++i) chart.appendSample(i);
    CHECK(retain, chart.samples().size() == 12);
    for (int i = 0; i < 12; ++i) CHECK(retain, chart.samples().at(i) == i + 2);
    chart.clearSamples();
    CHECK(retain, chart.samples().isEmpty());

    chart.appendSample(0);
    CHECK(project, chart.points(plot).first() == QPointF(120, 90));
    chart.appendSample(2);
    chart.appendSample(8);
    const auto points = chart.points(plot);
    CHECK(project, points.first() == plot.bottomLeft() && points.last() == plot.topRight());
    CHECK(ratio, points.at(1) == QPointF(120, 70));
    CHECK(ratio, chart.points(QRectF(4, 6, 80, 40)).at(1) == QPointF(44, 36));

    // Look for a connected stroke between two equal samples, away from the
    // labels and markers. Respect device scaling and avoid font/pixel hashes.
    const auto hasStroke = [&chart]() {
        const QImage image = chart.grab().toImage();
        if (image.isNull()) return false;
        const auto scale = image.devicePixelRatio();
        for (int y = int(32 * scale); y < int((chart.height() - 24) * scale); ++y) {
            const auto color = image.pixelColor(image.width() / 2, y);
            if (color.blue() - color.red() > 90 && color.blue() - color.green() > 55) return true;
        }
        return false;
    };
    chart.clearSamples();
    CHECK(project, !hasStroke());
    chart.appendSample(5);
    chart.appendSample(5);
    CHECK(project, hasStroke());
    chart.resize(200, 124);
    CHECK(project, hasStroke());
    chart.appendSample((std::numeric_limits<int>::max)());
    CHECK(project, chart.points(plot).last() == plot.topRight());
    chart.clearSamples();
    CHECK(retain, !hasStroke());
    return 0;
}

"""
