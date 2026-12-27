#include <QApplication>
#include <QCoreApplication>
#include <QDir>
#include <QFile>
#include <QFont>
#include <QHBoxLayout>
#include <QKeyEvent>
#include <QLabel>
#include <QLineF>
#include <QMouseEvent>
#include <QPainter>
#include <QPen>
#include <QPointF>
#include <QPushButton>
#include <QRandomGenerator>
#include <QSoundEffect>
#include <QTimer>
#include <QUrl>
#include <QVBoxLayout>
#include <QWidget>

#include <cmath>
#include <cstddef>
#include <vector>

class DellThrowerWindow;

static double random01()
{
    return QRandomGenerator::global()->generateDouble();
}

class GameCanvas : public QWidget
{
public:
    struct Projectile {
        double x;
        double y;
        double vx;
        double vy;
        double rotation;
        double rotationSpeed;
    };
    struct Effect {
        QPointF pos;
        std::vector<QPointF> lines;
        int life;
    };

    explicit GameCanvas(DellThrowerWindow *window);

    std::vector<Projectile> projectiles;
    std::vector<Effect> effects;
    double spinAngle = 0.0;
    DellThrowerWindow *window;

protected:
    void paintEvent(QPaintEvent *event) override;
    void mousePressEvent(QMouseEvent *event) override;
};

class DellThrowerWindow : public QWidget
{
public:
    explicit DellThrowerWindow(QWidget *parent = nullptr);

    void gameLoop();
    void autoThrowTick();
    void throwDell();
    void buyPower();
    void buyAuto();
    void resetGame();
    void updateLabels();

protected:
    void keyPressEvent(QKeyEvent *event) override;

private:
    GameCanvas *canvas = nullptr;
    QLabel *thrownLabel = nullptr;
    QLabel *powerInfoLabel = nullptr;
    QLabel *autoInfoLabel = nullptr;
    QLabel *statusLabel = nullptr;
    QPushButton *powerButton = nullptr;
    QPushButton *autoButton = nullptr;
    QSoundEffect *normalSound = nullptr;
    QSoundEffect *bassSound = nullptr;

    int dells = 0;
    int level = 1;
    int autoCount = 0;
    int powerCost = 10;
    int autoCost = 25;
};

static QString findSoundFile(const QString &fileName)
{
    const QDir appDir(QCoreApplication::applicationDirPath());
    const QString direct = appDir.filePath(fileName);
    if (QFile::exists(direct))
        return direct;
    const QString fallback = appDir.filePath(QStringLiteral("../share/dell-thrower/") + fileName);
    if (QFile::exists(fallback))
        return fallback;
    return direct;
}

GameCanvas::GameCanvas(DellThrowerWindow *window)
    : QWidget(window), window(window)
{
    setFixedSize(600, 220);
    setStyleSheet(QStringLiteral("border: 1px solid #000; background: #fff;"));
    setCursor(Qt::PointingHandCursor);
    setFocusPolicy(Qt::ClickFocus);
}

void GameCanvas::mousePressEvent(QMouseEvent *event)
{
    Q_UNUSED(event);
    window->throwDell();
}

void GameCanvas::paintEvent(QPaintEvent *event)
{
    Q_UNUSED(event);
    QPainter painter(this);
    painter.setRenderHint(QPainter::Antialiasing, true);

    painter.setPen(QPen(QBrush(Qt::black, Qt::SolidPattern), 2.0,
                         Qt::SolidLine, Qt::SquareCap, Qt::BevelJoin));
    painter.drawLine(QLine(0, 180, 600, 180));
    painter.drawEllipse(QRectF(30, 125, 20, 20));
    painter.drawLine(QLine(40, 145, 40, 170));
    painter.drawLine(QLine(40, 170, 30, 180));
    painter.drawLine(QLine(40, 170, 50, 180));

    painter.save();
    painter.translate(QPointF(40.0, 150.0));
    painter.rotate(57.29577951308232 * spinAngle);
    painter.drawLine(QLine(0, 0, 15, 5));
    painter.restore();

    for (const Projectile &p : projectiles) {
        painter.save();
        painter.translate(QPointF(p.x, p.y));
        painter.rotate(57.29577951308232 * p.rotation);
        painter.setBrush(QBrush(Qt::white, Qt::SolidPattern));
        painter.drawRect(QRect(-12, -15, 24, 30));
        painter.drawEllipse(QRectF(-5.0, -8.0, 10.0, 10.0));
        const QFont font(QStringLiteral("Monospace"), 7, -1, false);
        painter.setFont(font);
        painter.drawText(QPointF(-10.0, 11.0), QStringLiteral("DELL"));
        painter.restore();
    }

    painter.setPen(QPen(QBrush(Qt::black, Qt::SolidPattern), 1.0,
                         Qt::SolidLine, Qt::SquareCap, Qt::BevelJoin));
    for (const Effect &effect : effects) {
        for (const QPointF &lineEnd : effect.lines) {
            const QLineF line(effect.pos, effect.pos + lineEnd);
            painter.drawLines(&line, 1);
        }
    }
}

DellThrowerWindow::DellThrowerWindow(QWidget *parent)
    : QWidget(parent), normalSound(new QSoundEffect(this)), bassSound(new QSoundEffect(this))
{
    setWindowTitle(QStringLiteral("Dell Thrower"));
    setFixedSize(650, 480);
    setStyleSheet(QStringLiteral("background: #ffffff; color: #000000; font-family: monospace;"));

    auto *layout = new QVBoxLayout(this);

    auto *titleLabel = new QLabel(QStringLiteral("DELL THROWER"), this);
    titleLabel->setFont(QFont(QStringLiteral("Monospace"), 14, 700, false));
    layout->addWidget(titleLabel);

    layout->addWidget(new QLabel(QStringLiteral("Ready to smash laptops"), this));

    thrownLabel = new QLabel(QStringLiteral("Dells Thrown: 0"), this);
    thrownLabel->setFont(QFont(QStringLiteral("Monospace"), 16, 700, false));
    layout->addWidget(thrownLabel);

    statusLabel = new QLabel(this);
    layout->addWidget(statusLabel);

    canvas = new GameCanvas(this);
    layout->addWidget(canvas);

    auto *actionRow = new QHBoxLayout();
    auto *throwButton = new QPushButton(QStringLiteral("THROW DELL [SPACE / CLICK]"), this);
    connect(throwButton, &QAbstractButton::clicked, this, [this]() { throwDell(); });
    actionRow->addWidget(throwButton);
    auto *resetButton = new QPushButton(QStringLiteral("RESET"), this);
    connect(resetButton, &QAbstractButton::clicked, this, [this]() { resetGame(); });
    actionRow->addWidget(resetButton);
    layout->addLayout(actionRow);

    auto *powerRow = new QHBoxLayout();
    powerInfoLabel = new QLabel(this);
    powerButton = new QPushButton(this);
    connect(powerButton, &QAbstractButton::clicked, this, [this]() { buyPower(); });
    powerRow->addWidget(powerInfoLabel);
    powerRow->addWidget(powerButton);
    layout->addLayout(powerRow);

    auto *autoRow = new QHBoxLayout();
    autoInfoLabel = new QLabel(this);
    autoButton = new QPushButton(this);
    connect(autoButton, &QAbstractButton::clicked, this, [this]() { buyAuto(); });
    autoRow->addWidget(autoInfoLabel);
    autoRow->addWidget(autoButton);
    layout->addLayout(autoRow);

    normalSound->setSource(QUrl::fromLocalFile(findSoundFile(QStringLiteral("1.wav"))));
    bassSound->setSource(QUrl::fromLocalFile(findSoundFile(QStringLiteral("2.wav"))));

    auto *gameTimer = new QTimer(this);
    connect(gameTimer, &QTimer::timeout, this, [this]() { gameLoop(); });
    gameTimer->start(16);

    auto *autoTimer = new QTimer(this);
    connect(autoTimer, &QTimer::timeout, this, [this]() { autoThrowTick(); });
    autoTimer->start(1000);

    updateLabels();
    setFocus(Qt::OtherFocusReason);
}

void DellThrowerWindow::updateLabels()
{
    thrownLabel->setText(QStringLiteral("Dells Thrown: %1").arg(dells));
    powerInfoLabel->setText(QStringLiteral("Stronger Throw (+1 power) | Level: %1").arg(level));
    autoInfoLabel->setText(QStringLiteral("Auto Thrower (+1/sec) | Count: %1").arg(autoCount));
    powerButton->setText(QStringLiteral("Cost: %1").arg(powerCost));
    autoButton->setText(QStringLiteral("Cost: %1").arg(autoCost));
    powerButton->setEnabled(dells >= powerCost);
    autoButton->setEnabled(dells >= autoCost);

    int percent;
    QString audio;
    if (level <= 15) {
        percent = static_cast<int>(std::round((((level - 1) / 14.0) * 0.9 + 0.1) * 100.0));
        audio = QStringLiteral("Normal (1.wav)");
    } else {
        percent = static_cast<int>(std::round(((level - 15) * 0.05 + 0.7) * 100.0));
        if (percent > 100)
            percent = 100;
        audio = QStringLiteral("BASS BOOSTED (2.wav)");
    }
    statusLabel->setText(QStringLiteral("Throw Power: Level %1 | Audio: %2 @ %3% volume")
                             .arg(level).arg(audio).arg(percent));
}

void DellThrowerWindow::throwDell()
{
    const int currentLevel = level;
    if (currentLevel <= 15) {
        double volume = ((currentLevel - 1) / 14.0) * 0.9 + 0.1;
        volume = qMax(0.1, volume);
        volume = qMin(1.0, volume);
        normalSound->setVolume(static_cast<float>(volume));
        normalSound->stop();
        normalSound->play();
    } else {
        double volume = (currentLevel - 15) * 0.05 + 0.7;
        volume = qMin(1.0, volume);
        bassSound->setVolume(static_cast<float>(volume));
        bassSound->stop();
        bassSound->play();
    }

    canvas->spinAngle = -1.5707963267948966;

    const double vx = 10.0 + random01() * 4.0;
    const double vy = -5.0 - random01() * 3.0;
    canvas->projectiles.push_back({65.0, 135.0, vx, vy, 0.0, 0.2});

    dells += level;
    updateLabels();
}

void DellThrowerWindow::buyPower()
{
    if (dells < powerCost)
        return;
    const int oldCost = powerCost;
    dells -= oldCost;
    ++level;
    powerCost = static_cast<int>(oldCost * 1.5);
    updateLabels();
}

void DellThrowerWindow::buyAuto()
{
    if (dells < autoCost)
        return;
    const int oldCost = autoCost;
    dells -= oldCost;
    ++autoCount;
    autoCost = static_cast<int>(oldCost * 1.6);
    updateLabels();
}

void DellThrowerWindow::resetGame()
{
    dells = 0;
    level = 1;
    autoCount = 0;
    powerCost = 10;
    autoCost = 25;
    canvas->projectiles.clear();
    canvas->effects.clear();
    canvas->spinAngle = 0.0;
    canvas->update();
    updateLabels();
}

void DellThrowerWindow::autoThrowTick()
{
    for (int i = 0; i < autoCount; ++i) {
        const int delay = static_cast<int>(random01() * 800.0);
        QTimer::singleShot(delay, this, [this]() { throwDell(); });
    }
}

void DellThrowerWindow::gameLoop()
{
    if (canvas->spinAngle < 0.0) {
        canvas->spinAngle += 0.2;
        if (canvas->spinAngle > 0.0)
            canvas->spinAngle = 0.0;
    }

    auto &projectiles = canvas->projectiles;
    for (size_t i = 0; i < projectiles.size();) {
        GameCanvas::Projectile &p = projectiles[i];
        p.x += p.vx;
        p.y += p.vy;
        p.vy += 0.5;
        p.rotation += p.rotationSpeed;
        if (p.x >= 580.0 || p.y >= 180.0) {
            GameCanvas::Effect effect;
            effect.pos = QPointF(qMin(585.0, p.x), 180.0);
            effect.life = 30;
            for (int j = 0; j < 3; ++j) {
                const double ox = (random01() - 0.5) * 16.0;
                const double oy = (random01() - 0.5) * 16.0;
                effect.lines.emplace_back(ox, oy);
            }
            canvas->effects.push_back(std::move(effect));
            projectiles.erase(projectiles.begin() + static_cast<std::ptrdiff_t>(i));
        } else {
            ++i;
        }
    }

    auto &effects = canvas->effects;
    for (size_t i = 0; i < effects.size();) {
        effects[i].life -= 1;
        if (effects[i].life <= 0) {
            effects.erase(effects.begin() + static_cast<std::ptrdiff_t>(i));
        } else {
            ++i;
        }
    }

    canvas->update();
}

void DellThrowerWindow::keyPressEvent(QKeyEvent *event)
{
    if (event->key() == Qt::Key_Space) {
        throwDell();
        return;
    }
    QWidget::keyPressEvent(event);
}

int main(int argc, char **argv)
{
    QApplication app(argc, argv);
    DellThrowerWindow window;
    window.show();
    return app.exec();
}
