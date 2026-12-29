#include <QApplication>
#include <QEvent>
#include <QFile>
#include <QFileSystemWatcher>
#include <QPointer>
#include <QPushButton>
#include <QStandardPaths>
#include <QStyle>
#include <QStyleFactory>
#include <QStylePlugin>
#include <QTimer>

// The folder in the properties window is a button to choose another icon. Flat, it only shows a box under the mouse.
class IconButtons final : public QObject
{
public:
    using QObject::QObject;

    bool eventFilter(QObject *object, QEvent *event) override
    {
        if (event->type() == QEvent::Polish && object->inherits("KIconButton")) {
            if (auto *button = qobject_cast<QPushButton *>(object))
                button->setFlat(true);
        }
        return false;
    }
};

class CallasGlassStyle final : public QStylePlugin
{
    Q_OBJECT
    Q_PLUGIN_METADATA(IID QStyleFactoryInterface_iid FILE "callas-dolphin-style.json")

public:
    QStyle *create(const QString &key) override
    {
        if (key != QStringLiteral("callas-glass"))
            return nullptr;

        auto *style = QStyleFactory::create(QStringLiteral("kvantum"));
        auto *application = qobject_cast<QApplication *>(QCoreApplication::instance());
        if (!style || !application)
            return style;
        application->installEventFilter(new IconButtons(application));

        const QString directory = QStandardPaths::writableLocation(QStandardPaths::ConfigLocation)
            + QStringLiteral("/Kvantum/CallasOSGlassDolphin");
        const QString marker = directory + QStringLiteral("/.palette");
        // Only the titlebar follows these colours: KWin is told which scheme to draw it with.
        // Each palette has a file of its own, because KWin never reads the same one again.
        const auto titlebar = [application, directory, marker] {
            const QString scheme = directory + QStringLiteral("/titulo-%1.colors").arg(QString::fromLatin1(paletteRevision(marker)));
            if (!QFile::exists(scheme))
                return;
            application->setProperty("KDE_COLOR_SCHEME_PATH", scheme);
            // A window that is already open only asks for its scheme again after this event.
            QEvent changed(QEvent::ApplicationPaletteChange);
            QCoreApplication::sendEvent(application, &changed);
        };
        // Dolphin starts by clearing the property.
        QTimer::singleShot(0, application, titlebar);
        auto *watcher = new QFileSystemWatcher({directory}, application);
        connect(watcher, &QFileSystemWatcher::directoryChanged, application,
                [marker, titlebar, active = QPointer<QStyle>(style), revision = paletteRevision(marker)]() mutable {
            // Keep a style the user selected while Dolphin is open.
            if (QApplication::style() != active.data())
                return;
            const auto next = paletteRevision(marker);
            if (next.isEmpty() || revision == next)
                return;
            if (auto *updated = QStyleFactory::create(QStringLiteral("kvantum"))) {
                active = updated;
                revision = next;
                QApplication::setStyle(updated);
                titlebar();
            }
        });
        return style;
    }

private:
    static QByteArray paletteRevision(const QString &marker)
    {
        QFile file(marker);
        return file.open(QIODevice::ReadOnly) ? file.read(64) : QByteArray();
    }
};

#include "callas-dolphin-style.moc"
