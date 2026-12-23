package com.quickinspect.inspect;

import net.minecraft.client.Minecraft;
import net.minecraft.core.BlockPos;
import net.minecraft.network.chat.Component;
import net.minecraft.resources.Identifier;
import net.minecraft.tags.BlockTags;
import net.minecraft.world.entity.Entity;
import net.minecraft.world.entity.LivingEntity;
import net.minecraft.world.entity.npc.villager.Villager;
import net.minecraft.world.entity.npc.villager.VillagerData;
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
            String profession = formatProfession(data.profession().unwrapKey()
                    .map(key -> key.identifier().getPath())
                    .orElse("none"));
            String levelLabel = levelBadge(data.level());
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
        Identifier id = Identifier.tryParse(rawId);
        String path = id != null ? id.getPath() : rawId;
        int colon = path.indexOf(':');
        if (colon >= 0) {
            path = path.substring(colon + 1);
        }
        if (path.equals("none") || path.isBlank()) {
            return "Unemployed";
        }
        String[] parts = path.split("[_\s]+");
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
