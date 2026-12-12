package inputx;

import com.google.gson.JsonArray;
import com.google.gson.JsonObject;
import java.util.HashSet;
import java.util.Set;
import java.util.function.Predicate;
import net.minecraft.client.Minecraft;
import net.minecraft.core.BlockPos;
import net.minecraft.world.Container;
import net.minecraft.world.item.ItemStack;
import net.minecraft.world.item.enchantment.Enchantments;
import net.minecraft.world.level.BlockGetter;
import net.minecraft.world.level.ClipContext;
import net.minecraft.world.level.block.Block;
import net.minecraft.world.level.block.Blocks;
import net.minecraft.world.level.block.state.BlockState;
import net.minecraft.world.phys.HitResult;
import net.minecraft.world.phys.Vec3;
import net.minecraft.world.phys.shapes.CollisionContext;

/** Sample the visible first-person view, never a volume of potential ore positions. */
final class Ore {
    private Ore() {}

    private static final Set<Block> OVERWORLD = Set.of(
            Blocks.COAL_ORE, Blocks.COPPER_ORE, Blocks.IRON_ORE, Blocks.GOLD_ORE,
            Blocks.REDSTONE_ORE, Blocks.LAPIS_ORE, Blocks.DIAMOND_ORE, Blocks.EMERALD_ORE,
            Blocks.DEEPSLATE_COAL_ORE, Blocks.DEEPSLATE_COPPER_ORE, Blocks.DEEPSLATE_IRON_ORE,
            Blocks.DEEPSLATE_GOLD_ORE, Blocks.DEEPSLATE_REDSTONE_ORE, Blocks.DEEPSLATE_LAPIS_ORE,
            Blocks.DEEPSLATE_DIAMOND_ORE, Blocks.DEEPSLATE_EMERALD_ORE);

    static boolean overworld(BlockState state) {
        return OVERWORLD.contains(state.getBlock());
    }

    static void tools(Container inventory, JsonObject out) {
        JsonArray remaining = new JsonArray(36), silk = new JsonArray(36);
        for (int i = 0; i < 36; i++) {
            ItemStack stack = inventory.getItem(i);
            remaining.add(stack.isDamageableItem() ? Math.max(0, stack.getMaxDamage() - stack.getDamageValue()) : 0);
            silk.add(stack.getEnchantments().keySet().stream().anyMatch(e -> e.is(Enchantments.SILK_TOUCH)));
        }
        out.add("remaining", remaining);
        out.add("silkTouch", silk);
    }

    static JsonArray visible(BlockGetter level, Vec3 eye, Vec3 forward, Vec3 right, Vec3 up,
                             double reach, CollisionContext context, Predicate<Vec3> visible) {
        JsonArray result = new JsonArray();
        Set<BlockPos> seen = new HashSet<>();
        // The edge vectors already include the horizontal and vertical half-FOV.
        // Only an actual first intersection is eligible for identification.
        for (int row = -9; row <= 9; row++) {
            Vec3 line = forward.add(up.scale(row / 9.0));
            for (int col = -16; col <= 16; col++) {
                Vec3 end = eye.add(line.add(right.scale(col / 16.0)).normalize().scale(reach));
                var hit = level.clip(new ClipContext(eye, end, ClipContext.Block.OUTLINE, ClipContext.Fluid.ANY, context));
                BlockPos at = hit.getBlockPos();
                if (hit.getType() != HitResult.Type.BLOCK || hit.isInside() || hit.isWorldBorderHit()
                        || seen.contains(at)) continue;
                // Aim near the middle of the exposed face to avoid grazing the
                // neighboring block. Require another clear ray to that exact face.
                Vec3 aim = Vec3.atCenterOf(at).relative(hit.getDirection(), .4999);
                if (eye.distanceToSqr(aim) > reach * reach) continue;
                var check = level.clip(new ClipContext(eye, aim, ClipContext.Block.OUTLINE, ClipContext.Fluid.ANY, context));
                if (check.getType() != HitResult.Type.BLOCK || !check.getBlockPos().equals(at)
                        || check.getDirection() != hit.getDirection() || !visible.test(check.getLocation())) continue;
                seen.add(at);
                BlockState b = level.getBlockState(at);
                if (!b.is(Blocks.DIAMOND_ORE) && !b.is(Blocks.DEEPSLATE_DIAMOND_ORE)
                        && !b.is(Blocks.IRON_ORE) && !b.is(Blocks.DEEPSLATE_IRON_ORE)) continue;
                JsonObject o = new JsonObject();
                o.addProperty("x", at.getX());
                o.addProperty("y", at.getY());
                o.addProperty("z", at.getZ());
                o.addProperty("id", Observe.block(b));
                o.addProperty("aimX", aim.x);
                o.addProperty("aim", aim.y);
                o.addProperty("aimZ", aim.z);
                result.add(o);
                if (result.size() >= 32) return result;
            }
        }
        return result;
    }

    static JsonObject read(Minecraft mc) {
        if (!LocalView.available(mc)) throw new IllegalStateException("No private single-player view");
        JsonObject out = Observe.read(mc, "state");
        tools(mc.player.getInventory(), out);
        Observe.drops(mc, out);
        out.add("ores", new JsonArray());
        var camera = mc.gameRenderer.mainCamera();
        if (!out.get("survival").getAsBoolean() || !camera.isInitialized()
                || camera.isDetached() || camera.entity() != mc.player) return out;
        Visible view = new Visible(mc, out);
        Vec3 forward = Vec3.directionFromRotation(mc.player.getXRot(), mc.player.getYRot());
        Vec3 right = Vec3.directionFromRotation(0, mc.player.getYRot() + 90);
        Vec3 up = right.cross(forward);
        double half = Math.tan(Math.toRadians(camera.getFov() * .5));
        double aspect = (double) mc.getWindow().getWidth() / Math.max(1, mc.getWindow().getHeight());
        out.add("ores", visible(mc.level, view.eye, forward, right.scale(half * aspect), up.scale(half),
                Math.min(6, mc.player.blockInteractionRange()), view.context,
                surface -> view.inFrame(surface) && !view.obstructed(surface)));
        return out;
    }
}
