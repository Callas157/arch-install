// Rounds the whole Dolphin window and gives its titlebar the same glass as the rest of it.
// Breeze squares the corners as soon as a window touches an edge of the screen, and never asks for blur there.
// KWin clips the contents and the blur by the radius that the decoration reports, but not the titlebar, which Breeze
// paints with a smaller curve and in several layers that add up. So the titlebar is painted here, in one layer.
// Breeze also pushes the shadow two pixels under the window, where it shows through the glass as a thin dark line.
#include <effect/effecthandler.h>
#include <effect/effectwindow.h>
#include <scene/decorationitem.h>
#include <scene/imageitem.h>
#include <scene/outlinedborderitem.h>
#include <scene/windowitem.h>
#include <window.h>

#include <KColorScheme>
#include <KColorUtils>
#include <KDecoration3/DecoratedWindow>
#include <KDecoration3/Decoration>
#include <KDecoration3/DecorationButtonGroup>
#include <KDecoration3/DecorationSettings>
#include <KDecoration3/DecorationShadow>

#include <QFontMetricsF>
#include <QPainter>
#include <QPainterPath>
#include <QPointer>
#include <QRegion>

#include <memory>
#include <unordered_map>
#include <vector>

namespace
{
constexpr qreal RADIUS = 14;

// The setters are protected: they were made for the decoration itself.
struct Frame : KDecoration3::Decoration
{
    static void apply(KDecoration3::Decoration *decoration, const KDecoration3::BorderRadius &radius, const QRegion &blur, bool opaque)
    {
        // Without this, KWin draws the titlebar of a maximized window as a solid colour.
        if (decoration->isOpaque() != opaque)
            (decoration->*(&Frame::setOpaque))(opaque);
        if (decoration->borderRadius() != radius)
            (decoration->*(&Frame::setBorderRadius))(radius);
        const auto outline = decoration->borderOutline();
        if (outline.thickness() > 0 && outline.radius() != radius)
            (decoration->*(&Frame::setBorderOutline))(KDecoration3::BorderOutline(outline.thickness(), outline.color(), radius));
        if (decoration->blurRegion() != blur)
            (decoration->*(&Frame::setBlurRegion))(blur);
    }

    static void cast(KDecoration3::Decoration *decoration, const std::shared_ptr<KDecoration3::DecorationShadow> &shadow)
    {
        (decoration->*(&Frame::setShadow))(shadow);
    }
};

class Titlebar : public KWin::ImageItem
{
public:
    Titlebar(KWin::Window *window, KDecoration3::Decoration *decoration, KWin::Item *parent)
        : KWin::ImageItem(parent)
        , m_window(window)
        , m_decoration(decoration)
    {
        connect(decoration, &KDecoration3::Decoration::damaged, this, &Titlebar::refresh);
        connect(decoration, &KDecoration3::Decoration::bordersChanged, this, &Titlebar::refresh);
        connect(decoration->window(), &KDecoration3::DecoratedWindow::sizeChanged, this, &Titlebar::refresh);
        connect(window, &KWin::Window::targetScaleChanged, this, &Titlebar::refresh);
        refresh();
    }

    void refresh()
    {
        if (!m_decoration)
            return; // The window is closing: keep the last image.
        m_changed = true;
        setSize(QSizeF(m_decoration->size().width(), m_decoration->borderTop()));
        discardQuads();
        scheduleRepaint(rect());
    }

protected:
    void preprocess(KWin::ItemRenderer *renderer) override
    {
        if (m_changed && m_decoration) {
            m_changed = false;
            m_image = draw();
            discardQuads();
        }
        KWin::ImageItem::preprocess(renderer);
    }

private:
    QImage draw() const
    {
        const qreal scale = std::max<qreal>(1, m_window->targetScale());
        const QRectF bar(0, 0, m_decoration->size().width(), m_decoration->borderTop());
        if (bar.isEmpty())
            return QImage();
        QImage image((bar.size() * scale).toSize(), QImage::Format_ARGB32_Premultiplied);
        image.setDevicePixelRatio(scale);
        image.fill(Qt::transparent);

        const auto client = m_decoration->window();
        const auto group = client->isActive() ? KDecoration3::ColorGroup::Active : KDecoration3::ColorGroup::Inactive;
        QPainter painter(&image);
        painter.setRenderHint(QPainter::Antialiasing);
        const qreal radius = m_decoration->borderRadius().topLeft();
        // Longer than the image, so that only the top is round.
        QPainterPath glass;
        glass.addRoundedRect(bar.adjusted(0, 0, 0, radius), radius, radius);
        painter.fillPath(glass, client->color(group, KDecoration3::ColorRole::TitleBar));

        qreal left = 0, right = 0;
        const auto groups = m_decoration->findChildren<KDecoration3::DecorationButtonGroup *>();
        for (const auto *buttons : groups) {
            if (buttons->geometry().isEmpty())
                continue;
            if (buttons->geometry().center().x() < bar.center().x())
                left = std::max(left, buttons->geometry().right());
            else
                right = std::max(right, bar.right() - buttons->geometry().left());
        }
        const auto settings = m_decoration->settings();
        const qreal gap = 2 * settings->smallSpacing();
        const QRectF room = bar.adjusted(left + gap, 0, -right - gap, 0);
        if (room.width() > 0) {
            painter.setFont(settings->font());
            painter.setPen(client->color(group, KDecoration3::ColorRole::Foreground));
            const QFontMetricsF metrics(settings->font());
            const QString text = metrics.elidedText(client->caption(), Qt::ElideMiddle, room.width());
            // In the middle of the window, unless the buttons are in the way.
            const qreal width = metrics.horizontalAdvance(text) + 1;
            const qreal x = std::max(room.left(), std::min(bar.center().x() - width / 2, room.right() - width));
            painter.drawText(QRectF(x, 0, width, bar.height()), Qt::AlignCenter | Qt::TextSingleLine, text);
        }
        for (auto *buttons : groups) {
            painter.save();
            buttons->paint(&painter, bar);
            painter.restore();
        }
        return image;
    }

    KWin::Window *m_window;
    QPointer<KDecoration3::Decoration> m_decoration;
    bool m_changed = true;
};
}

class CallasDolphinCorners : public KWin::Effect
{
    Q_OBJECT

public:
    CallasDolphinCorners()
    {
        connect(KWin::effects, &KWin::EffectsHandler::windowAdded, this, &CallasDolphinCorners::follow);
        connect(KWin::effects, &KWin::EffectsHandler::windowDeleted, this, &CallasDolphinCorners::clear);
        const auto windows = KWin::effects->stackingOrder();
        for (auto *window : windows)
            follow(window);
    }

    ~CallasDolphinCorners() override
    {
        const auto windows = KWin::effects->stackingOrder();
        for (auto *window : windows) {
            if (!isDolphin(window))
                continue;
            clear(window);
            if (auto *item = window->windowItem()->decorationItem())
                item->setVisible(true);
            if (auto *decoration = window->decoration()) {
                decoration->disconnect(this);
                Frame::apply(decoration, KDecoration3::BorderRadius(), QRegion(), decoration->window()->isMaximized());
                for (const auto &shadow : m_shadows) {
                    if (shadow.cut == decoration->shadow() && !shadow.source.expired())
                        Frame::cast(decoration, shadow.source.lock());
                }
            }
        }
    }

    bool isActive() const override
    {
        return false; // Only prepares the items that KWin draws.
    }

private:
    struct Glass
    {
        std::unique_ptr<Titlebar> titlebar;
        std::unique_ptr<KWin::OutlinedBorderItem> outline;
    };

    // Breeze shares one shadow among all windows, so Dolphin needs a copy of its own.
    struct Shadow
    {
        std::weak_ptr<KDecoration3::DecorationShadow> source;
        std::shared_ptr<KDecoration3::DecorationShadow> cut;
    };

    static bool isDolphin(KWin::EffectWindow *window)
    {
        const auto names = window->windowClass().split(QLatin1Char(' '));
        return window->isNormalWindow()
            && (names.contains(QStringLiteral("org.kde.dolphin")) || names.contains(QStringLiteral("dolphin")));
    }

    void follow(KWin::EffectWindow *window)
    {
        if (!isDolphin(window))
            return;
        connect(window, &KWin::EffectWindow::windowDecorationChanged, this, [this, window] { frame(window); });
        connect(window, &KWin::EffectWindow::windowFrameGeometryChanged, this, [this, window] { shape(window); });
        frame(window);
    }

    void clear(KWin::EffectWindow *window)
    {
        const auto glass = m_glass.find(window);
        if (glass == m_glass.end())
            return;
        KWin::effects->makeOpenGLContextCurrent(); // The items own textures.
        m_glass.erase(glass);
    }

    void frame(KWin::EffectWindow *window)
    {
        clear(window);
        auto *decoration = window->decoration();
        if (!decoration || window->isDeleted())
            return;
        const auto again = [this, window] { shape(window); };
        // Breeze sets its own values again when the window moves to an edge, changes focus or is maximized.
        connect(decoration, &KDecoration3::Decoration::borderRadiusChanged, this, again);
        connect(decoration, &KDecoration3::Decoration::borderOutlineChanged, this, again);
        connect(decoration, &KDecoration3::Decoration::opaqueChanged, this, again);
        connect(decoration, &KDecoration3::Decoration::shadowChanged, this, [this, window] { shade(window); });
        connect(decoration->window(), &KDecoration3::DecoratedWindow::paletteChanged, this, [this, window] { border(window); });
        shape(window);
        shade(window);

        auto *item = window->windowItem();
        if (!item->decorationItem())
            return; // Breeze keeps painting it.
        auto &glass = m_glass[window];
        glass.titlebar = std::make_unique<Titlebar>(window->window(), decoration, item->windowContainer());
        glass.titlebar->stackAfter(item->decorationItem()); // And under the contents.
        // It takes the outline along.
        item->decorationItem()->setVisible(false);
        border(window);
    }

    void shape(KWin::EffectWindow *window)
    {
        auto *decoration = window->decoration();
        if (m_busy || !decoration || window->isDeleted())
            return;
        m_busy = true;
        const auto rect = decoration->rect().toAlignedRect();
        Frame::apply(decoration,
                     decoration->window()->isMaximized() ? KDecoration3::BorderRadius() : KDecoration3::BorderRadius(RADIUS),
                     QRegion(0, 0, rect.width(), qRound(decoration->borderTop())), false);
        m_busy = false;
        border(window);
    }

    void shade(KWin::EffectWindow *window)
    {
        auto *decoration = window->decoration();
        if (!decoration || window->isDeleted())
            return;
        const auto source = decoration->shadow();
        if (!source)
            return;
        // While the focus fades, Breeze makes a new shadow for each frame.
        std::erase_if(m_shadows, [&source](const Shadow &shadow) { return shadow.source.expired() && shadow.cut != source; });
        for (const auto &shadow : m_shadows) {
            if (shadow.cut == source)
                return;
            if (shadow.source.lock() == source) {
                Frame::cast(decoration, std::shared_ptr(shadow.cut));
                return;
            }
        }
        QImage image = source->shadow().convertToFormat(QImage::Format_ARGB32_Premultiplied);
        if (image.isNull())
            return;
        QPainter painter(&image);
        painter.setRenderHint(QPainter::Antialiasing);
        painter.setCompositionMode(QPainter::CompositionMode_DestinationOut);
        painter.setPen(Qt::NoPen);
        painter.setBrush(Qt::black);
        painter.drawRoundedRect(QRectF(image.rect()) - source->padding(), RADIUS, RADIUS);
        painter.end();
        const auto cut = std::make_shared<KDecoration3::DecorationShadow>();
        cut->setPadding(source->padding());
        cut->setInnerShadowRect(source->innerShadowRect());
        cut->setShadow(image);
        m_shadows.push_back({source, cut});
        Frame::cast(decoration, cut);
    }

    void border(KWin::EffectWindow *window)
    {
        const auto found = m_glass.find(window);
        auto *decoration = window->decoration();
        if (found == m_glass.end() || !decoration)
            return;
        auto &[titlebar, outline] = found->second;
        titlebar->refresh();
        if (decoration->borderOutline().isNull()) {
            outline.reset();
            return;
        }
        // The same colour as in Breeze, which would only follow a new theme when the window is resized.
        const auto client = decoration->window();
        const auto group = client->isActive() ? KDecoration3::ColorGroup::Active : KDecoration3::ColorGroup::Inactive;
        const auto color = KColorUtils::mix(client->color(group, KDecoration3::ColorRole::Frame),
                                            client->palette().text().color(), KColorScheme::frameContrast());
        const auto given = decoration->borderOutline();
        const auto line = KWin::BorderOutline::from(KDecoration3::BorderOutline(given.thickness(), color, given.radius()));
        if (!outline) {
            outline = std::make_unique<KWin::OutlinedBorderItem>(decoration->rect(), line, window->windowItem()->windowContainer());
        } else {
            outline->setInnerRect(decoration->rect());
            outline->setOutline(line);
        }
    }

    std::unordered_map<KWin::EffectWindow *, Glass> m_glass;
    std::vector<Shadow> m_shadows;
    bool m_busy = false;
};

KWIN_EFFECT_FACTORY(CallasDolphinCorners, "callas-dolphin-corners.json")

#include "callas-dolphin-corners.moc"
