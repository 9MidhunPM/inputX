package inputx.mixin;

import inputx.Fullbright;
import net.minecraft.client.Minecraft;
import net.minecraft.client.renderer.LightmapRenderStateExtractor;
import net.minecraft.client.renderer.state.LightmapRenderState;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.injection.At;
import org.spongepowered.asm.mixin.injection.Inject;
import org.spongepowered.asm.mixin.injection.callback.CallbackInfo;

@Mixin(LightmapRenderStateExtractor.class)
abstract class LightmapLayer {
    @Inject(method = "extract", at = @At("TAIL"))
    private void inputxLighting(LightmapRenderState state, float partialTick, CallbackInfo ci) {
        Fullbright.apply(Minecraft.getInstance(), state);
    }
}
