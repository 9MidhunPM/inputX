package inputx;

import com.google.gson.JsonObject;
import net.minecraft.client.Minecraft;
import net.minecraft.core.BlockPos;
import net.minecraft.world.InteractionHand;
import net.minecraft.world.phys.BlockHitResult;
import net.minecraft.world.phys.HitResult;

/** Use the game's survival/creative block interaction, once per checked client tick. */
final class Dig {
    static BlockPos target;
    static String original;
    static int slot;
    static long last;

    static void stop(Minecraft mc) {
        if (target != null && mc.gameMode != null) mc.gameMode.stopDestroyBlock();
        target = null;
    }

    static boolean step(Minecraft mc, BlockPos pos, String id, boolean begin, JsonObject out) {
        if (begin) {
            if (mc.gameMode.isDestroying() || target != null) return false;
            original = id;
            slot = mc.player.getInventory().getSelectedSlot();
        } else if (!pos.equals(target) || !id.equals(original)) return false;
        String actual = BlockView.inspect(mc,pos.getX(),pos.getY(),pos.getZ());
        if (!begin && actual.equals("air")) {
            out.addProperty("done",true);
            stop(mc);
            return true;
        }
        if (!actual.equals(id) || mc.player.getInventory().getSelectedSlot()!=slot
                || !(mc.hitResult instanceof BlockHitResult hit) || hit.getType()!=HitResult.Type.BLOCK
                || !hit.getBlockPos().equals(pos) || mc.options.keyAttack.isDown()
                || mc.player.isUsingItem() || !mc.player.onGround()) return false;
        // BlockView validates the current hit directly. Keep the telemetry
        // and inventory scans out of the time-sensitive mining loop.
        JsonObject view = new JsonObject();
        BlockView.add(mc,view);
        if (!view.get("safeBreak").getAsBoolean()) return false;
        if (!mc.player.isCreative() && Ore.overworld(mc.level.getBlockState(pos))
                && !view.get("canHarvest").getAsBoolean()) return false;
        target = pos;
        last = System.nanoTime();
        boolean started = begin ? mc.gameMode.startDestroyBlock(pos, hit.getDirection())
                                : mc.gameMode.continueDestroyBlock(pos, hit.getDirection());
        if (started) mc.player.swing(InteractionHand.MAIN_HAND, mc.player.getMainHandItem().getAttackAnimation(), false);
        boolean done = mc.level.getBlockState(pos).isAir();
        out.addProperty("done",done);
        if (done) stop(mc);
        return started || done;
    }
}
