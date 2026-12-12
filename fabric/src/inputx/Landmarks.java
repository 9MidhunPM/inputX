package inputx;

import com.google.gson.JsonArray;
import com.google.gson.JsonObject;
import net.minecraft.client.Camera;
import net.minecraft.client.Minecraft;
import net.minecraft.core.BlockPos;
import net.minecraft.world.level.ClipContext;
import net.minecraft.world.level.block.Blocks;
import net.minecraft.world.level.block.DoorBlock;
import net.minecraft.world.level.block.state.BlockState;
import net.minecraft.world.level.block.state.properties.DoubleBlockHalf;
import net.minecraft.world.phys.AABB;
import net.minecraft.world.phys.HitResult;
import net.minecraft.world.phys.Vec3;

/** Visible ordinary chests and wooden door panels. Never access container contents. */
public final class Landmarks {
    private Landmarks() {}

    private static boolean candidate(BlockState state) {
        return state.is(Blocks.CHEST) || (state.getBlock() instanceof DoorBlock
                && DoorBlock.isWoodenDoor(state)
                && state.getValue(DoorBlock.HALF) == DoubleBlockHalf.LOWER);
    }

    private static boolean visible(Minecraft mc, Vec3 eye, Vec3 target, BlockPos base, boolean door) {
        if (eye.distanceToSqr(target) > 32*32) return false;
        var hit = mc.level.clip(new ClipContext(eye, target, ClipContext.Block.OUTLINE,
                                                ClipContext.Fluid.ANY, mc.player));
        if (hit.getType() != HitResult.Type.BLOCK || hit.isInside()
                || !(hit.getBlockPos().equals(base) || door && hit.getBlockPos().equals(base.above())))
            return false;
        Vec3 end = hit.getLocation();
        return mc.level.getEntities(mc.player, new AABB(eye,end).inflate(.05),
                e -> e.isPickable() && e.getBoundingBox().clip(eye,end).isPresent()).isEmpty();
    }

    private static void add(Minecraft mc, Camera camera, BlockPos base, BlockState state, JsonArray out) {
        boolean door = state.getBlock() instanceof DoorBlock;
        if (door && !mc.level.getBlockState(base.above()).is(state.getBlock())) return;
        var shape = state.getShape(mc.level,base);
        if (shape.isEmpty()) return;
        // A door occupies just 3/16 of its block. Test the real panel rather
        // than a point in the empty space behind it, including when swung open.
        Vec3 middle = shape.bounds().move(base).getCenter();
        Vec3 eye = mc.player.getEyePosition();
        for (int i = 0; i < (door ? 2 : 1); i++) {
            Vec3 target = door && i == 0 ? middle.add(0,.85,0) : middle;
            if (!camera.getCullFrustum().pointInFrustum(target.x,target.y,target.z)
                    || !visible(mc, camera.position(), target, base, door)
                    || !visible(mc, eye, target, base, door)) continue;
            JsonObject o = new JsonObject();
            o.addProperty("kind", door ? "door" : "chest");
            o.addProperty("id", Observe.block(state));
            o.addProperty("x", base.getX());
            o.addProperty("y", base.getY());
            o.addProperty("z", base.getZ());
            o.addProperty("aim", target.y);
            o.addProperty("aimX", target.x);
            o.addProperty("aimZ", target.z);
            if (door) o.addProperty("open", state.getValue(DoorBlock.OPEN));
            out.add(o);
            return;
        }
    }

    public static JsonObject read(Minecraft mc) {
        if (!LocalView.available(mc)) throw new IllegalStateException("No private single-player view");
        JsonObject result = Observe.read(mc, "state");
        JsonArray out = new JsonArray();
        result.add("landmarks", out);
        Camera camera = mc.gameRenderer.mainCamera();
        if (!camera.isInitialized() || camera.isDetached() || camera.entity() != mc.player) return result;
        BlockPos center = mc.player.blockPosition();
        int minY = Math.max(mc.level.getMinY(), center.getY()-6);
        int maxY = Math.min(mc.level.getMaxY(), center.getY()+6);
        int tests = 0;
        // Skip unloaded chunks and sections whose palettes have no relevant
        // blocks. This never asks a server for chunks or block entity data.
        for (int cx = (center.getX()-32)>>4; cx <= (center.getX()+32)>>4; cx++) {
            for (int cz = (center.getZ()-32)>>4; cz <= (center.getZ()+32)>>4; cz++) {
                var chunk = mc.level.getChunkSource().getChunkNow(cx,cz);
                if (chunk == null) continue;
                for (int sy = minY>>4; sy <= maxY>>4; sy++) {
                    var section = chunk.getSection(mc.level.getSectionIndexFromSectionY(sy));
                    if (!section.maybeHas(Landmarks::candidate)) continue;
                    for (int y = Math.max(minY,sy*16); y <= Math.min(maxY,sy*16+15); y++) {
                        for (int x = 0; x < 16; x++) for (int z = 0; z < 16; z++) {
                            var state = section.getBlockState(x, y & 15, z);
                            if (!candidate(state)) continue;
                            BlockPos pos = new BlockPos(cx*16+x, y, cz*16+z);
                            if (mc.player.getEyePosition().distanceToSqr(Vec3.atCenterOf(pos)) > 33*33
                                    || !camera.getCullFrustum().isVisible(new AABB(pos).expandTowards(0,1,0)))
                                continue;
                            if (++tests > 256 || out.size() >= 64) {
                                // A partial list would bias the target selector.
                                result.add("landmarks", new JsonArray());
                                return result;
                            }
                            add(mc,camera,pos,state,out);
                        }
                    }
                }
            }
        }
        return result;
    }
}
