package com.quickinspect;

import com.quickinspect.config.ModConfig;
import com.quickinspect.render.InspectHudRenderer;
import net.fabricmc.api.ClientModInitializer;
import net.fabricmc.fabric.api.client.rendering.v1.hud.HudElementRegistry;
import net.minecraft.resources.Identifier;

public final class QuickInspectClient implements ClientModInitializer {
    public static final String MOD_ID = "quickinspect";

    @Override
    public void onInitializeClient() {
        ModConfig.load();

        // In Fabric API builds exposing HudElementRegistry:
        HudElementRegistry.addLast(
                Identifier.fromNamespaceAndPath(MOD_ID, "hud"),
                InspectHudRenderer::render
        );

        // If your 26.4.1 Fabric API build still exposes HudRenderCallback:
        // HudRenderCallback.EVENT.register(InspectHudRenderer::render);
    }
}