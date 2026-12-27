// Rounds the whole Dolphin window and blurs what is behind its titlebar.
// Breeze squares the corners as soon as a window touches an edge of the screen, and never asks for blur there.
// KWin itself clips the window by the radius that the decoration reports, so nothing is drawn here.
#include <effect/effecthandler.h>
#include <effect/effectwindow.h>

#include <KDecoration3/DecoratedWindow>
#include <KDecoration3/Decoration>

#include <QRegion>

namespace
{
constexpr qreal RADIUS = 14;

// The setters are protected: they were made for the decoration itself.
struct Frame : KDecoration3::Decoration
{
    static void apply(KDecoration3::Decoration *decoration, const KDecoration3::BorderRadius &radius, const QRegion &blur)
    {
        if (decoration->borderRadius() != radius)
            (decoration->*(&Frame::setBorderRadius))(radius);
        const auto outline = decoration->borderOutline();
        if (outline.thickness() > 0 && outline.radius() != radius)
            (decoration->*(&Frame::setBorderOutline))(KDecoration3::BorderOutline(outline.thickness(), outline.color(), radius));
        if (decoration->blurRegion() != blur)
            (decoration->*(&Frame::setBlurRegion))(blur);
    }
};
}

class CallasDolphinCorners : public KWin::Effect
{
    Q_OBJECT

public:
    CallasDolphinCorners()
    {
        connect(KWin::effects, &KWin::EffectsHandler::windowAdded, this, &CallasDolphinCorners::follow);
        const auto windows = KWin::effects->stackingOrder();
        for (auto *window : windows)
            follow(window);
    }

    ~CallasDolphinCorners() override
    {
        const auto windows = KWin::effects->stackingOrder();
        for (auto *window : windows) {
            if (isDolphin(window) && window->decoration())
                Frame::apply(window->decoration(), KDecoration3::BorderRadius(), QRegion());
        }
    }

    bool isActive() const override
    {
        return false; // Never takes part in the drawing.
    }

private:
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

    void frame(KWin::EffectWindow *window)
    {
        auto *decoration = window->decoration();
        if (!decoration)
            return;
        const auto again = [this, window] { shape(window); };
        // Breeze sets its own values again when the window moves to an edge, changes focus or is maximized.
        connect(decoration, &KDecoration3::Decoration::borderRadiusChanged, this, again);
        connect(decoration, &KDecoration3::Decoration::borderOutlineChanged, this, again);
        shape(window);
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
                     QRegion(0, 0, rect.width(), qRound(decoration->borderTop())));
        m_busy = false;
    }

    bool m_busy = false;
};

KWIN_EFFECT_FACTORY(CallasDolphinCorners, "callas-dolphin-corners.json")

#include "callas-dolphin-corners.moc"
