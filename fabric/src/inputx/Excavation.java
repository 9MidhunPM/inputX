package inputx;

import com.google.gson.JsonArray;
import com.google.gson.JsonObject;
import java.util.List;
import java.util.Set;
import net.minecraft.client.Minecraft;
import net.minecraft.client.multiplayer.ClientLevel;
import net.minecraft.core.BlockPos;
import net.minecraft.core.Direction;
import net.minecraft.tags.BlockTags;
import net.minecraft.world.entity.item.FallingBlockEntity;
import net.minecraft.world.level.BlockGetter;
import net.minecraft.world.level.block.Block;
import net.minecraft.world.level.block.Blocks;
import net.minecraft.world.level.block.Fallable;
import net.minecraft.world.level.block.state.BlockState;
import net.minecraft.world.phys.AABB;

/** Check room for a reversible step. Only the crosshair query identifies a material to mine. */
public final class Excavation {
    private Excavation() {}

    private static final Set<Block> NATURAL = Set.of(
            Blocks.STONE, Blocks.DIRT, Blocks.GRASS_BLOCK, Blocks.COARSE_DIRT,
            Blocks.PODZOL, Blocks.ROOTED_DIRT, Blocks.GRANITE, Blocks.DIORITE, Blocks.ANDESITE);

    private static boolean loaded(ClientLevel level, BlockPos pos) {
        return level.isInWorldBounds(pos) && level.getWorldBorder().isWithinBounds(pos)
                && level.getChunkSource().hasChunk(pos.getX() >> 4, pos.getZ() >> 4);
    }

    private static boolean grass(BlockState state) {
        return Terrain.undergrowth(state);
    }

    static boolean soil(BlockState state) {
        return state.is(Blocks.GRASS_BLOCK) || state.is(Blocks.DIRT) || state.is(Blocks.COARSE_DIRT)
                || state.is(Blocks.PODZOL) || state.is(Blocks.ROOTED_DIRT);
    }

    private static boolean adjacent(BlockGetter level, BlockPos at) {
        for (Direction face : Direction.values()) {
            BlockPos pos = at.relative(face);
            BlockState state = level.getBlockState(pos);
            if (!state.getFluidState().isEmpty() || state.hasBlockEntity()
                    || state.is(Blocks.MAGMA_BLOCK) || state.is(Blocks.TNT)
                    || state.is(Blocks.CACTUS) || state.is(Blocks.POWDER_SNOW)
                    || state.getBlock() instanceof Fallable) return false;
            if (grass(state)) continue;
            if (face.getAxis().isHorizontal() && state.is(BlockTags.FLOWERS)
                    && !state.is(Blocks.WITHER_ROSE)) continue;
            if (!state.isAir() && !state.isCollisionShapeFullBlock(level, pos)) return false;
        }
        return true;
    }

    // The floor will sit one block below the current standing height. Need
    // four open cells above it for the player's jump back to the upper level.
    // -2 means unsafe. -1..2 is the next cut relative to standing height.
    // 3 means no cut remains. Do not expose buried block IDs to the client.
    static int next(BlockGetter level, BlockPos feet) {
        if (!NATURAL.contains(level.getBlockState(feet.below(2)).getBlock())) return -2;
        int top = 3;
        for (int dy = 2; dy >= -1; dy--) {
            BlockPos p = feet.above(dy);
            BlockState b = level.getBlockState(p);
            if (b.isAir()) continue;
            if ((!grass(b) && !NATURAL.contains(b.getBlock())) || !adjacent(level, p)) return -2;
            // A thin plant above eye level cannot be targeted through its
            // soil. Removing the checked supporting soil clears it naturally.
            if (dy == 2 && grass(b) && soil(level.getBlockState(p.below()))) continue;
            if (top == 3) top = dy;
        }
        return top;
    }

    static boolean entry(BlockGetter level, BlockPos feet) {
        if (!NATURAL.contains(level.getBlockState(feet.below()).getBlock())) return false;
        for (int i=0; i<=2; i++) {
            BlockState state = level.getBlockState(feet.above(i));
            if (!state.isAir() && !grass(state)) return false;
        }
        return true;
    }

    public static JsonObject read(Minecraft mc) {
        JsonObject out = Observe.read(mc, "state");
        JsonArray options = new JsonArray();
        out.add("quarry", options);
        var p = mc.player;
        ClientLevel level = mc.level;
        if (!LocalView.available(mc) || p.isCreative() || !p.mayBuild() || !p.onGround()
                || p.getAbilities().flying || p.isPassenger() || p.isUsingItem()) return out;
        BlockPos origin = BlockPos.containing(p.getX(), p.getY() + .5, p.getZ());
        for (Direction d : List.of(Direction.SOUTH, Direction.WEST, Direction.NORTH, Direction.EAST)) {
            BlockPos near = origin.relative(d), far = near.relative(d);
            // Check the whole neighbor shell before reading even one block.
            boolean valid = true;
            for (BlockPos at : BlockPos.betweenClosed(near.offset(-2,-2,-2), near.offset(2,3,2))) {
                if (!loaded(level, at)) { valid = false; break; }
            }
            if (!valid) continue;
            AABB room = new AABB(near).minmax(new AABB(far)).expandTowards(0,-1,0).expandTowards(0,4,0);
            if (!level.getEntities(p, room, e -> e.isPickable() || e instanceof FallingBlockEntity).isEmpty())
                continue;
            int first = next(level, near), second = next(level, far);
            if (first == -2 || second == -2) continue;
            JsonObject option = new JsonObject();
            option.addProperty("dx", d.getStepX());
            option.addProperty("dz", d.getStepZ());
            option.addProperty("near", first);
            option.addProperty("far", second);
            option.addProperty("entry", entry(level, near) && entry(level, far));
            options.add(option);
        }
        return out;
    }
}
