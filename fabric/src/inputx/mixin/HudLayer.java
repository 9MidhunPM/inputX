package inputx.mixin;

import inputx.Hud;
import net.minecraft.client.Minecraft;
import net.minecraft.client.gui.GuiGraphicsExtractor;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.injection.At;
import org.spongepowered.asm.mixin.injection.Inject;
import org.spongepowered.asm.mixin.injection.callback.CallbackInfo;

@Mixin(net.minecraft.client.gui.Hud.class)
abstract class HudLayer {
    @Inject(method = "extractRenderState", at = @At("TAIL"))
    private void inputxCue(GuiGraphicsExtractor graphics, CallbackInfo ci) {
        Hud.draw(Minecraft.getInstance(), graphics);
    }
}
