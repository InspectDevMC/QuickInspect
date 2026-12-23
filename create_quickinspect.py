from __future__ import annotations

import argparse
from pathlib import Path

FILES: dict[str, str] = {
    "gradle.properties": """org.gradle.jvmargs=-Xmx2G
org.gradle.parallel=true

minecraft_version=26.4.1
loom_version=1.9.+
loader_version=0.16.10
fabric_version=0.115.0+26.4.1
mod_version=1.0.0
maven_group=com.quickinspect
archives_base_name=quickinspect
""",
    "build.gradle": """plugins {
    id 'fabric-loom' version "${project.loom_version}"
    id 'maven-publish'
}

version = project.mod_version
group = project.maven_group

base {
    archivesName = project.archives_base_name
}

repositories {
    mavenCentral()
    maven { url = 'https://maven.fabricmc.net/' }
}

dependencies {
    minecraft "com.mojang:minecraft:${project.minecraft_version}"
    mappings loom.officialMojangMappings()
    modImplementation "net.fabricmc:fabric-loader:${project.loader_version}"
    modImplementation "net.fabricmc.fabric-api:fabric-api:${project.fabric_version}"
}

java {
    toolchain {
        languageVersion = JavaLanguageVersion.of(21)
    }
    withSourcesJar()
}

tasks.withType(JavaCompile).configureEach {
    it.options.release = 21
}

processResources {
    inputs.property "version", project.version
    filesMatching("fabric.mod.json") {
        expand "version": project.version
    }
}
""",
    "src/main/resources/fabric.mod.json": """{
  "schemaVersion": 1,
  "id": "quickinspect",
  "version": "${version}",
  "name": "QuickInspect",
  "description": "Clean client-side HUD card showing block tool requirements, crop growth, and entity/villager info.",
  "authors": ["QuickInspect"],
  "license": "MIT",
  "environment": "client",
  "entrypoints": {
    "client": [
      "com.quickinspect.QuickInspectClient"
    ]
  },
  "depends": {
    "fabricloader": ">=0.16.0",
    "minecraft": ">=26.4.1",
    "java": ">=21"
  }
}
""",
    "src/main/java/com/quickinspect/QuickInspectClient.java": """package com.quickinspect;

import com.quickinspect.config.ModConfig;
import com.quickinspect.render.InspectHudRenderer;
import net.fabricmc.api.ClientModInitializer;
import net.fabricmc.fabric.api.client.rendering.v1.HudElementRegistry;
import net.minecraft.resources.ResourceLocation;

public final class QuickInspectClient implements ClientModInitializer {
    public static final String MOD_ID = "quickinspect";

    @Override
    public void onInitializeClient() {
        ModConfig.load();

        // In Fabric API builds exposing HudElementRegistry:
        HudElementRegistry.addLast(
                ResourceLocation.fromNamespaceAndPath(MOD_ID, "hud"),
                InspectHudRenderer::render
        );

        // If your 26.4.1 Fabric API build still exposes HudRenderCallback:
        // HudRenderCallback.EVENT.register(InspectHudRenderer::render);
    }
}
""",
    "src/main/java/com/quickinspect/config/ModConfig.java": """package com.quickinspect.config;

import com.google.gson.Gson;
import com.google.gson.GsonBuilder;
import net.fabricmc.loader.api.FabricLoader;

import java.io.IOException;
import java.io.Reader;
import java.io.Writer;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;

public final class ModConfig {
    private static final Gson GSON = new GsonBuilder().setPrettyPrinting().create();
    private static final Path CONFIG_PATH = FabricLoader.getInstance()
            .getConfigDir()
            .resolve("quickinspect.json");

    private static ModConfig instance;

    public boolean enabled = true;
    public int x = 12;
    public int y = 12;

    public static ModConfig get() {
        if (instance == null) {
            instance = load();
        }
        return instance;
    }

    public static ModConfig load() {
        if (!Files.exists(CONFIG_PATH)) {
            ModConfig defaults = new ModConfig();
            defaults.save();
            return defaults;
        }

        try (Reader reader = Files.newBufferedReader(CONFIG_PATH, StandardCharsets.UTF_8)) {
            ModConfig loaded = GSON.fromJson(reader, ModConfig.class);
            if (loaded == null) {
                return new ModConfig();
            }
            loaded.x = Math.max(0, loaded.x);
            loaded.y = Math.max(0, loaded.y);
            return loaded;
        } catch (IOException | RuntimeException e) {
            ModConfig fallback = new ModConfig();
            fallback.save();
            return fallback;
        }
    }

    public void save() {
        try {
            Files.createDirectories(CONFIG_PATH.getParent());
            try (Writer writer = Files.newBufferedWriter(CONFIG_PATH, StandardCharsets.UTF_8)) {
                GSON.toJson(this, writer);
            }
        } catch (IOException ignored) {
            // Keep HUD running even if disk write fails.
        }
    }
}
""",
    "src/main/java/com/quickinspect/inspect/TargetAnalyzer.java": """package com.quickinspect.inspect;

import net.minecraft.client.Minecraft;
import net.minecraft.core.BlockPos;
import net.minecraft.network.chat.Component;
import net.minecraft.resources.ResourceLocation;
import net.minecraft.tags.BlockTags;
import net.minecraft.world.entity.Entity;
import net.minecraft.world.entity.LivingEntity;
import net.minecraft.world.entity.npc.Villager;
import net.minecraft.world.entity.npc.VillagerData;
import net.minecraft.world.item.ItemStack;
import net.minecraft.world.level.Level;
import net.minecraft.world.level.block.Block;
import net.minecraft.world.level.block.CropBlock;
import net.minecraft.world.level.block.state.BlockState;
import net.minecraft.world.phys.BlockHitResult;
import net.minecraft.world.phys.EntityHitResult;
import net.minecraft.world.phys.HitResult;
import org.jetbrains.annotations.Nullable;

import java.util.Locale;

public final class TargetAnalyzer {

    public enum Kind {
        BLOCK,
        ENTITY
    }

    public record InspectionData(
            Kind kind,
            Component title,
            @Nullable String subtitle,
            @Nullable ItemStack icon,
            boolean requiresTool,
            @Nullable String toolRequirement,
            @Nullable Integer cropPercent,
            boolean isLiving,
            float health,
            float maxHealth,
            int armor,
            @Nullable String villagerBadge
    ) {
        public String signature() {
            if (kind == Kind.BLOCK) {
                return "B:" + title.getString() + ":" + cropPercent + ":" + toolRequirement;
            }
            return "E:" + title.getString() + ":" + villagerBadge;
        }
    }

    private TargetAnalyzer() {
    }

    @Nullable
    public static InspectionData analyze(Minecraft client, @Nullable HitResult hitResult) {
        if (hitResult == null || client.level == null) {
            return null;
        }

        if (hitResult.getType() == HitResult.Type.BLOCK && hitResult instanceof BlockHitResult blockHit) {
            return analyzeBlock(client.level, blockHit.getBlockPos());
        }

        if (hitResult.getType() == HitResult.Type.ENTITY && hitResult instanceof EntityHitResult entityHit) {
            return analyzeEntity(entityHit.getEntity());
        }

        return null;
    }

    @Nullable
    private static InspectionData analyzeBlock(Level level, BlockPos pos) {
        BlockState state = level.getBlockState(pos);
        if (state.isAir()) {
            return null;
        }

        Block block = state.getBlock();
        Component title = block.getName();
        ItemStack icon = new ItemStack(block.asItem());
        ItemStack renderIcon = icon.isEmpty() ? null : icon;

        boolean requiresTool = state.requiresCorrectToolForDrops();
        String toolType = detectToolType(state);
        String toolTier = detectToolTier(state);

        String toolRequirement = null;
        if (toolType != null) {
            toolRequirement = toolTier != null
                    ? toolType + " / " + toolTier + (requiresTool ? "" : " (optional)")
                    : toolType + (requiresTool ? "" : " (optional)");
        } else if (requiresTool) {
            toolRequirement = "Tool required";
        }

        Integer cropPercent = null;
        if (state.hasProperty(CropBlock.AGE)) {
            int age = state.getValue(CropBlock.AGE);
            int maxAge = CropBlock.MAX_AGE;
            if (block instanceof CropBlock cropBlock) {
                maxAge = cropBlock.getMaxAge();
            }
            if (maxAge > 0) {
                cropPercent = Math.min(100, Math.max(0, Math.round((age * 100.0f) / maxAge)));
            }
        }

        String subtitle = cropPercent != null
                ? "Growth: " + cropPercent + "%"
                : toolRequirement;

        return new InspectionData(
                Kind.BLOCK,
                title,
                subtitle,
                renderIcon,
                requiresTool,
                toolRequirement,
                cropPercent,
                false,
                0f,
                0f,
                0,
                null
        );
    }

    private static InspectionData analyzeEntity(Entity entity) {
        Component title = entity.getDisplayName();
        boolean isLiving = entity instanceof LivingEntity;
        float health = 0f;
        float maxHealth = 0f;
        int armor = 0;
        String villagerBadge = null;

        if (entity instanceof LivingEntity living) {
            isLiving = true;
            health = Math.max(0f, living.getHealth());
            maxHealth = Math.max(1f, living.getMaxHealth());
            armor = living.getArmorValue();
        }

        if (entity instanceof Villager villager) {
            VillagerData data = villager.getVillagerData();
            String profession = formatProfession(data.getProfession().toString());
            String levelLabel = levelBadge(data.getLevel());
            villagerBadge = profession + " • " + levelLabel;
        }

        String subtitle = villagerBadge != null
                ? villagerBadge
                : (isLiving && armor > 0 ? "Armor: " + armor : null);

        return new InspectionData(
                Kind.ENTITY,
                title,
                subtitle,
                null,
                false,
                null,
                null,
                isLiving,
                health,
                maxHealth,
                armor,
                villagerBadge
        );
    }

    @Nullable
    private static String detectToolType(BlockState state) {
        if (state.is(BlockTags.MINEABLE_WITH_PICKAXE)) return "Pickaxe";
        if (state.is(BlockTags.MINEABLE_WITH_AXE)) return "Axe";
        if (state.is(BlockTags.MINEABLE_WITH_SHOVEL)) return "Shovel";
        if (state.is(BlockTags.MINEABLE_WITH_HOE)) return "Hoe";
        return null;
    }

    @Nullable
    private static String detectToolTier(BlockState state) {
        if (state.is(BlockTags.NEEDS_DIAMOND_TOOL)) return "Diamond";
        if (state.is(BlockTags.NEEDS_IRON_TOOL)) return "Iron";
        if (state.is(BlockTags.NEEDS_STONE_TOOL)) return "Stone";
        return null;
    }

    private static String formatProfession(String rawId) {
        ResourceLocation id = ResourceLocation.tryParse(rawId);
        String path = id != null ? id.getPath() : rawId;
        int colon = path.indexOf(':');
        if (colon >= 0) {
            path = path.substring(colon + 1);
        }
        if (path.equals("none") || path.isBlank()) {
            return "Unemployed";
        }
        String[] parts = path.split("[_\\s]+");
        StringBuilder sb = new StringBuilder();
        for (String part : parts) {
            if (part.isEmpty()) continue;
            if (!sb.isEmpty()) sb.append(' ');
            sb.append(part.substring(0, 1).toUpperCase(Locale.ROOT))
              .append(part.substring(1).toLowerCase(Locale.ROOT));
        }
        return sb.toString();
    }

    private static String levelBadge(int level) {
        return switch (level) {
            case 1 -> "Novice";
            case 2 -> "Apprentice";
            case 3 -> "Journeyman";
            case 4 -> "Expert";
            case 5 -> "Master";
            default -> "Level " + level;
        };
    }
}
""",
    "src/main/java/com/quickinspect/render/InspectHudRenderer.java": """package com.quickinspect.render;

import com.quickinspect.config.ModConfig;
import com.quickinspect.inspect.TargetAnalyzer;
import com.quickinspect.inspect.TargetAnalyzer.InspectionData;
import net.minecraft.client.DeltaTracker;
import net.minecraft.client.Minecraft;
import net.minecraft.client.gui.Font;
import net.minecraft.client.gui.GuiGraphics;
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

    public static void render(GuiGraphics graphics, DeltaTracker deltaTracker) {
        Minecraft client = Minecraft.getInstance();
        ModConfig config = ModConfig.get();

        if (!config.enabled || client.options.hideGui || client.screen != null || client.level == null) {
            return;
        }

        InspectionData current = TargetAnalyzer.analyze(client, client.hitResult);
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
        int screenWidth = client.getWindow().getGuiScaledWidth();

        boolean hasIcon = data.kind() == InspectionData.Kind.BLOCK && data.icon() != null && !data.icon().isEmpty();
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
            graphics.renderItem(icon, x + paddingX, iconY);
        }

        graphics.drawString(font, titleComponent, textX, cursorY, textPrimary, true);
        cursorY += 12;

        if (metaLine != null) {
            int metaColor = data.cropPercent() != null
                    ? applyAlpha(ACCENT_CROP, alphaByte)
                    : (data.requiresTool() ? applyAlpha(ACCENT_TOOL, alphaByte) : textSecondary);
            graphics.drawString(font, metaLine, textX, cursorY, metaColor, false);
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
                graphics.drawString(font, hpText, textX, cursorY + 8, armorTint, false);
            }
        }
    }

    @Nullable
    private static String buildMetaLine(InspectionData data) {
        if (data.kind() == InspectionData.Kind.BLOCK) {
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
""",
}


def main() -> None:
    parser = argparse.ArgumentParser(description="Populate QuickInspect mod files.")
    parser.add_argument(
        "--root",
        type=Path,
        default=Path.cwd(),
        help="Path to your existing quickinspect folder (default: current directory)",
    )
    parser.add_argument(
        "--force",
        action="store_true",
        help="Overwrite files if they already exist",
    )
    args = parser.parse_args()

    root: Path = args.root.resolve()
    created = 0
    skipped = 0

    for rel_path, content in FILES.items():
        target = root / rel_path
        target.parent.mkdir(parents=True, exist_ok=True)

        if target.exists() and not args.force:
            print(f"[SKIP]   {rel_path} (already exists; use --force to overwrite)")
            skipped += 1
            continue

        target.write_text(content.lstrip("\n"), encoding="utf-8", newline="\n")
        print(f"[WROTE]  {rel_path}")
        created += 1

    print(f"\nDone: {created} written, {skipped} skipped in {root}")


if __name__ == "__main__":
    main()