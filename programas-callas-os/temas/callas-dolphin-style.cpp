#include <QApplication>
#include <QFile>
#include <QFileSystemWatcher>
#include <QPointer>
#include <QStandardPaths>
#include <QStyle>
#include <QStyleFactory>
#include <QStylePlugin>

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

        const QString directory = QStandardPaths::writableLocation(QStandardPaths::ConfigLocation)
            + QStringLiteral("/Kvantum/CallasOSGlassDolphin");
        const QString marker = directory + QStringLiteral("/.palette");
        auto *watcher = new QFileSystemWatcher({directory}, application);
        connect(watcher, &QFileSystemWatcher::directoryChanged, application,
                [marker, active = QPointer<QStyle>(style), revision = paletteRevision(marker)]() mutable {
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
