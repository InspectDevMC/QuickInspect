package com.quickinspect.render;

import com.quickinspect.config.ModConfig;
import com.quickinspect.inspect.TargetAnalyzer;
import com.quickinspect.inspect.TargetAnalyzer.InspectionData;
import net.minecraft.client.Minecraft;
import net.minecraft.client.gui.Font;
import net.minecraft.client.gui.GuiGraphicsExtractor;
import net.minecraft.network.chat.Component;
import net.minecraft.world.item.ItemStack;
import org.jetbrains.annotations.Nullable;

import java.util.Locale;

public final class InspectHudRenderer {
    private static final int BG_COLOR = 0xCC14161D;
    private static final int BORDER_COLOR = 0xFF3B4252;
    private static final int TEXT_PRIMARY = 0xFFE5E9F0;
    private static final int TEXT_SECONDARY = 0xFFA3B1C6;
    private static final int ACCENT_TOOL = 0xFFEBCB8B;
    private static final int ACCENT_CROP = 0xFFA3BE8C;
    private static final int HP_BG = 0xFF2E3440;
    private static final int HP_FILL = 0xFFBF616A;
    private static final int ARMOR_COLOR = 0xFF88C0D0;

    private static final float FADE_SPEED_PER_TICK = 1.0f / 3.0f; // ~150ms at 20 TPS

    private static float alpha = 0f;
    @Nullable
    private static InspectionData lastValidData;
    @Nullable
    private static String lastSignature;

    private InspectHudRenderer() {
    }

    public static void render(GuiGraphicsExtractor graphics) {
        Minecraft client = Minecraft.getInstance();
        ModConfig config = ModConfig.get();

        if (!config.enabled || client.gui.hud.isHidden() || client.gui.screen() != null || client.level == null) {
            return;
        }

        InspectionData current = TargetAnalyzer.analyze(client, client.hitResult);
        var deltaTracker = graphics.deltaTracker();
        float dt = Math.min(1.0f, Math.max(0.0f, deltaTracker.getGameTimeDeltaPartialTick(false)));

        if (current != null) {
            lastValidData = current;
            lastSignature = current.signature();
            alpha = Math.min(1.0f, alpha + dt * FADE_SPEED_PER_TICK);
        } else {
            alpha = Math.max(0.0f, alpha - dt * FADE_SPEED_PER_TICK);
            if (alpha <= 0.005f) {
                lastValidData = null;
                lastSignature = null;
                return;
            }
        }

        InspectionData data = current != null ? current : lastValidData;
        if (data == null) {
            return;
        }

        Font font = client.font;
        int screenWidth = graphics.guiWidth();

        boolean hasIcon = data.kind() == TargetAnalyzer.Kind.BLOCK && data.icon() != null && !data.icon().isEmpty();
        int iconAreaWidth = hasIcon ? 22 : 0;

        Component titleComponent = data.title();
        int titleWidth = font.width(titleComponent);

        String metaLine = buildMetaLine(data);
        int metaWidth = metaLine != null ? font.width(metaLine) : 0;

        String hpText = null;
        int barWidth = 0;
        if (data.isLiving()) {
            hpText = String.format(Locale.ROOT, "%.1f / %.1f", data.health(), data.maxHealth());
            if (data.armor() > 0) {
                hpText += "  🛡 " + data.armor();
            }
            barWidth = Math.max(108, font.width(hpText) + 12);
        }

        int contentWidth = Math.max(titleWidth, Math.max(metaWidth, barWidth));
        int paddingX = 8;
        int paddingY = 7;
        int cardWidth = paddingX * 2 + iconAreaWidth + contentWidth;

        int lineHeight = 10;
        int cardHeight = paddingY * 2 + lineHeight;
        if (metaLine != null) {
            cardHeight += 12;
        }
        if (data.isLiving()) {
            cardHeight += 16;
        }

        int x = config.x;
        if (x < 0) {
            x = Math.max(4, (screenWidth - cardWidth) / 2);
        }
        int y = config.y;

        int alphaByte = Math.round(alpha * 255.0f);
        if (alphaByte <= 2) {
            return;
        }

        int bg = applyAlpha(BG_COLOR, alphaByte);
        int border = applyAlpha(BORDER_COLOR, alphaByte);
        int textPrimary = applyAlpha(TEXT_PRIMARY, alphaByte);
        int textSecondary = applyAlpha(TEXT_SECONDARY, alphaByte);

        // Card background + 1px border
        graphics.fill(x, y, x + cardWidth, y + cardHeight, bg);
        graphics.fill(x, y, x + cardWidth, y + 1, border);
        graphics.fill(x, y + cardHeight - 1, x + cardWidth, y + cardHeight, border);
        graphics.fill(x, y, x + 1, y + cardHeight, border);
        graphics.fill(x + cardWidth - 1, y, x + cardWidth, y + cardHeight, border);

        int textX = x + paddingX + iconAreaWidth;
        int cursorY = y + paddingY;

        if (hasIcon) {
            ItemStack icon = data.icon();
            int iconY = y + (cardHeight - 16) / 2;
            graphics.item(icon, x + paddingX, iconY);
        }

        graphics.text(font, titleComponent, textX, cursorY, textPrimary, true);
        cursorY += 12;

        if (metaLine != null) {
            int metaColor = data.cropPercent() != null
                    ? applyAlpha(ACCENT_CROP, alphaByte)
                    : (data.requiresTool() ? applyAlpha(ACCENT_TOOL, alphaByte) : textSecondary);
            graphics.text(font, metaLine, textX, cursorY, metaColor, false);
            cursorY += 12;
        }

        if (data.isLiving()) {
            float ratio = Math.max(0f, Math.min(1f, data.health() / Math.max(1f, data.maxHealth())));
            int fillWidth = Math.round(barWidth * ratio);

            graphics.fill(textX, cursorY, textX + barWidth, cursorY + 6, applyAlpha(HP_BG, alphaByte));
            if (fillWidth > 0) {
                graphics.fill(textX, cursorY, textX + fillWidth, cursorY + 6, applyAlpha(HP_FILL, alphaByte));
            }
            if (hpText != null) {
                int armorTint = data.armor() > 0 ? applyAlpha(ARMOR_COLOR, alphaByte) : textSecondary;
                graphics.text(font, hpText, textX, cursorY + 8, armorTint, false);
            }
        }
    }

    @Nullable
    private static String buildMetaLine(InspectionData data) {
        if (data.kind() == TargetAnalyzer.Kind.BLOCK) {
            if (data.cropPercent() != null && data.toolRequirement() != null) {
                return "Growth: " + data.cropPercent() + "% • " + data.toolRequirement();
            }
            return data.subtitle();
        }
        return data.villagerBadge();
    }

    private static int applyAlpha(int argb, int alphaByte) {
        int baseAlpha = (argb >>> 24) & 0xFF;
        int combined = (baseAlpha * alphaByte) / 255;
        return (combined << 24) | (argb & 0x00FFFFFF);
    }
}
