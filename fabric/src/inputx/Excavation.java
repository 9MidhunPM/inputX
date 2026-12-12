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
import net.minecraft.world.level.block.SnowLayerBlock;
import net.minecraft.world.level.block.state.BlockState;
import net.minecraft.world.phys.AABB;

/** Check room for a reversible step. Only the crosshair query identifies a material to mine. */
public final class Excavation {
    private Excavation() {}

    private static final Set<Block> NATURAL = Set.of(
            Blocks.STONE, Blocks.DIRT, Blocks.GRASS_BLOCK, Blocks.COARSE_DIRT,
            Blocks.PODZOL, Blocks.ROOTED_DIRT, Blocks.GRANITE, Blocks.DIORITE, Blocks.ANDESITE,
            Blocks.DEEPSLATE, Blocks.TUFF, Blocks.CALCITE);

    static boolean natural(BlockState state) {
        // The clearance check treats ore exactly like stone. It never reports
        // which material is present, even if a deeper cut will uncover ore.
        return NATURAL.contains(state.getBlock()) || Ore.overworld(state);
    }

    private static boolean loaded(ClientLevel level, BlockPos pos) {
        return level.isInWorldBounds(pos) && level.getWorldBorder().isWithinBounds(pos)
                && level.getChunkSource().hasChunk(pos.getX() >> 4, pos.getZ() >> 4);
    }

    static boolean grass(BlockState state) {
        return Terrain.undergrowth(state) || state.is(Blocks.SNOW) && state.getValue(SnowLayerBlock.LAYERS) == 1;
    }

    static boolean soil(BlockState state) {
        return state.is(Blocks.GRASS_BLOCK) || state.is(Blocks.DIRT) || state.is(Blocks.COARSE_DIRT)
                || state.is(Blocks.PODZOL) || state.is(Blocks.ROOTED_DIRT);
    }

    private static boolean sandOrGravel(BlockState state) {
        return state.is(Blocks.GRAVEL) || state.is(Blocks.SAND) || state.is(Blocks.RED_SAND);
    }

    // Only a side column can keep its support through every cut. Never
    // unload the base of the stack or rely on the other landing column.
    private static boolean stableSide(BlockGetter level, BlockPos pos, BlockPos other) {
        if (pos.getX() == other.getX() && pos.getZ() == other.getZ()) return false;
        for (int depth = 1; depth <= 16; depth++) {
            BlockPos below = pos.below(depth);
            if (below.getY() < level.getMinY()) return false;
            BlockState base = level.getBlockState(below);
            if (sandOrGravel(base)) continue;
            return (natural(base) || base.is(Blocks.SANDSTONE) || base.is(Blocks.RED_SANDSTONE)
                    || base.is(Blocks.BEDROCK)) && base.isCollisionShapeFullBlock(level, below);
        }
        return false;
    }

    static boolean adjacent(BlockGetter level, BlockPos at) {
        return adjacent(level, at, at);
    }

    static boolean adjacent(BlockGetter level, BlockPos at, BlockPos other) {
        for (Direction face : Direction.values()) {
            BlockPos pos = at.relative(face);
            BlockState state = level.getBlockState(pos);
            if (face.getAxis().isHorizontal() && sandOrGravel(state) && stableSide(level, pos, other))
                continue;
            if (!state.getFluidState().isEmpty() || state.hasBlockEntity()
                    || state.is(Blocks.MAGMA_BLOCK) || state.is(Blocks.TNT)
                    || state.is(Blocks.CACTUS) || state.is(Blocks.POWDER_SNOW) || state.is(Blocks.FROSTED_ICE)
                    || state.is(Blocks.WITHER_ROSE) || state.is(BlockTags.FIRE)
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
        return next(level, feet, -1, feet);
    }

    static int tunnel(BlockGetter level, BlockPos feet) {
        return next(level, feet, 0, feet);
    }

    private static int next(BlockGetter level, BlockPos feet, int bottom, BlockPos other) {
        if (!natural(level.getBlockState(feet.above(bottom-1)))) return -2;
        int top = 3;
        for (int dy = 2; dy >= bottom; dy--) {
            BlockPos p = feet.above(dy);
            BlockState b = level.getBlockState(p);
            if (!adjacent(level, p, other)) return -2;
            if (b.isAir()) continue;
            if (!grass(b) && !natural(b)) return -2;
            // A thin plant above eye level cannot be targeted through its
            // soil. Removing the checked supporting soil clears it naturally.
            if (dy == 2 && grass(b) && soil(level.getBlockState(p.below()))) continue;
            if (top == 3) top = dy;
        }
        return top;
    }

    static boolean entry(BlockGetter level, BlockPos feet) {
        if (!natural(level.getBlockState(feet.below()))) return false;
        for (int i=0; i<=2; i++) {
            BlockState state = level.getBlockState(feet.above(i));
            if (!state.isAir() && !grass(state)) return false;
        }
        return true;
    }

    private static void option(JsonArray options, Direction d, int near, int far, Boolean entry) {
        if (near == -2 || far == -2) return;
        JsonObject o = new JsonObject();
        o.addProperty("dx", d.getStepX());
        o.addProperty("dz", d.getStepZ());
        o.addProperty("near", near);
        o.addProperty("far", far);
        if (entry != null) o.addProperty("entry", entry);
        options.add(o);
    }

    public static JsonObject read(Minecraft mc) {
        JsonObject out = Observe.read(mc, "state");
        Ore.tools(mc.player.getInventory(), out);
        JsonArray options = new JsonArray(), tunnels = new JsonArray();
        out.add("quarry", options);
        out.add("tunnel", tunnels);
        var p = mc.player;
        ClientLevel level = mc.level;
        if (!LocalView.available(mc) || !out.get("survival").getAsBoolean() || !p.mayBuild() || !p.onGround()
                || p.getAbilities().flying || p.isPassenger() || p.isUsingItem()
                || p.isInWater() || p.isInLava() || p.isOnFire()) return out;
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
            option(options, d, next(level, near, -1, far), next(level, far, -1, near),
                    entry(level, near) && entry(level, far));
            option(tunnels, d, next(level, near, 0, far), next(level, far, 0, near), null);
        }
        return out;
    }
}
