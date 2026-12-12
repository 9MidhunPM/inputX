package inputx.mixin;

import inputx.LocalView;
import net.minecraft.client.Minecraft;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.injection.At;
import org.spongepowered.asm.mixin.injection.Inject;
import org.spongepowered.asm.mixin.injection.callback.CallbackInfo;

@Mixin(Minecraft.class)
abstract class Tick {
    @Inject(method = "runTick", at = @At("HEAD"))
    private void inputxFrame(boolean render, CallbackInfo ci) {
        LocalView.frame((Minecraft)(Object)this);
    }

    @Inject(method = "continueAttack", at = @At("HEAD"), cancellable = true)
    private void inputxContinue(boolean held, CallbackInfo ci) {
        // Between authorized mining ticks only, avoid the vanilla mouse-up
        // cancellation. Never synthesize a click on an entity.
        if (!held && LocalView.mining((Minecraft)(Object)this)) ci.cancel();
    }

    @Inject(method = "tick", at = @At("TAIL"))
    private void inputxTick(CallbackInfo ci) {
        LocalView.tick((Minecraft)(Object)this);
    }
}
