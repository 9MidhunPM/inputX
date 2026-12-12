package inputx;

import com.google.gson.JsonObject;
import net.minecraft.client.Minecraft;
import net.minecraft.core.BlockPos;
import net.minecraft.world.level.block.Blocks;
import net.minecraft.world.level.block.DoorBlock;
import net.minecraft.world.level.block.state.BlockState;
import net.minecraft.world.level.block.state.properties.DoubleBlockHalf;
import net.minecraft.world.phys.Vec3;

/** Visible ordinary chests and wooden door panels. Never access container contents. */
public final class Landmarks {
    private Landmarks() {}

    private static boolean candidate(BlockState state) {
        return state.is(Blocks.CHEST) || (state.getBlock() instanceof DoorBlock
                && DoorBlock.isWoodenDoor(state)
                && state.getValue(DoorBlock.HALF) == DoubleBlockHalf.LOWER);
    }

    private static void add(Minecraft mc, Visible frame, BlockPos base, BlockState state) {
        boolean door = state.getBlock() instanceof DoorBlock;
        if (door && !mc.level.getBlockState(base.above()).is(state.getBlock())) return;
        // Use the same set of panel/chest rays as route revalidation, even
        // when the lower part of a panel is hidden behind terrain.
        Vec3 target = Terrain.aim(mc.level,base,frame.eye,frame.context,
                surface -> !frame.inFrame(surface) || frame.obstructed(surface));
        if (target == null || !frame.inFrame(target)) return;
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
        frame.add(o,target);
    }

    public static JsonObject read(Minecraft mc) {
        if (!LocalView.available(mc)) throw new IllegalStateException("No private single-player view");
        JsonObject result = Observe.read(mc, "state");
        Visible frame = new Visible(mc,result);
        frame.scan(Landmarks::candidate, 2, (base,state) -> add(mc,frame,base,state));
        result.add("landmarks",frame.results());
        return result;
    }
}
