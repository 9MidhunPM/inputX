package inputx;

import com.google.gson.JsonObject;
import java.util.Set;
import net.minecraft.client.Minecraft;
import net.minecraft.client.multiplayer.ClientLevel;
import net.minecraft.client.player.LocalPlayer;
import net.minecraft.core.BlockPos;
import net.minecraft.core.Direction;
import net.minecraft.core.component.DataComponents;
import net.minecraft.core.registries.BuiltInRegistries;
import net.minecraft.tags.BlockTags;
import net.minecraft.world.entity.Entity;
import net.minecraft.world.item.BlockItem;
import net.minecraft.world.item.ItemStack;
import net.minecraft.world.level.ClipContext;
import net.minecraft.world.level.block.Block;
import net.minecraft.world.level.block.Blocks;
import net.minecraft.world.level.block.state.properties.BlockStateProperties;
import net.minecraft.world.level.block.Fallable;
import net.minecraft.world.level.block.state.BlockState;
import net.minecraft.world.phys.AABB;
import net.minecraft.world.phys.BlockHitResult;
import net.minecraft.world.phys.HitResult;
import net.minecraft.world.phys.Vec3;

/** Read-only checks for a single interaction with the currently targeted block. */
public final class BlockView {
    private static final Set<String> MATERIALS = Set.of(
            "grass_block", "dirt", "coarse_dirt", "rooted_dirt", "podzol", "moss_block",
            "stone", "cobblestone", "stone_bricks", "bricks", "granite", "andesite",
            "diorite", "deepslate", "cobbled_deepslate", "glass", "glowstone",
            "bookshelf", "clay", "obsidian");

    private BlockView() {}

    private static boolean loaded(ClientLevel level, BlockPos pos) {
        return level.isInWorldBounds(pos) && level.getWorldBorder().isWithinBounds(pos)
                && level.getChunkSource().hasChunk(pos.getX() >> 4, pos.getZ() >> 4);
    }

    private static boolean reachable(ClientLevel level, LocalPlayer p, BlockPos pos) {
        double reach = Math.min(6, p.blockInteractionRange());
        return loaded(level, pos) && new AABB(pos).distanceToSqr(p.getEyePosition()) <= reach * reach;
    }

    /** The hit can move to another face or through a gap immediately after a click. */
    public static String inspect(Minecraft mc, int x, int y, int z) {
        BlockPos pos = new BlockPos(x, y, z);
        if (!reachable(mc.level, mc.player, pos)) throw new IllegalArgumentException("Out of reach");
        return BuiltInRegistries.BLOCK.getKey(mc.level.getBlockState(pos).getBlock()).getPath();
    }

    private static boolean ordinary(ClientLevel level, BlockPos pos, BlockState state) {
        var key = BuiltInRegistries.BLOCK.getKey(state.getBlock());
        if (Terrain.undergrowth(state)) return true;
        if (!key.getNamespace().equals("minecraft") || state.hasBlockEntity()
                || !state.getFluidState().isEmpty() || state.getBlock() instanceof Fallable
                || !state.isCollisionShapeFullBlock(level, pos) || state.isSignalSource()
                || state.getMenuProvider(level, pos) != null) return false;
        return MATERIALS.contains(key.getPath()) || Excavation.natural(state) || state.is(BlockTags.LOGS)
                || state.is(BlockTags.PLANKS) || state.is(BlockTags.LEAVES)
                || state.is(BlockTags.ORES) || state.is(BlockTags.WOOL)
                || state.is(BlockTags.CONCRETE) || state.is(BlockTags.TERRACOTTA);
    }

    private static boolean removable(ClientLevel level, LocalPlayer p, BlockPos pos, BlockState state) {
        AABB cell = new AABB(pos);
        boolean overheadLog = state.is(BlockTags.LOGS) && pos.getY() >= p.getBoundingBox().maxY;
        if (state.getDestroySpeed(level, pos) < 0 || !overheadLog && cell.inflate(.04, 2, .04).intersects(p.getBoundingBox())
                || !level.getEntities(p, cell.inflate(.01, .1, .01), Entity::isPickable).isEmpty()) return false;
        for (Direction face : Direction.values()) {
            BlockPos at = pos.relative(face);
            if (!loaded(level, at)) return false;
            BlockState adjacent = level.getBlockState(at);
            if (!adjacent.getFluidState().isEmpty() || adjacent.hasBlockEntity()) return false;
            if (face == Direction.UP && adjacent.getBlock() instanceof Fallable) return false;
            if (face.getAxis().isHorizontal() && (Excavation.grass(adjacent)
                    || adjacent.is(BlockTags.FLOWERS) && !adjacent.is(Blocks.WITHER_ROSE))) continue;
            // Removing soil may also dislodge wild grass or leaf litter.
            // Keep crops, planted saplings, flowers and attachments protected.
            if (face == Direction.UP && Excavation.grass(adjacent) && Excavation.soil(state)) continue;
            if (Excavation.grass(state) && adjacent.is(state.getBlock())) continue;
            // Signs, torches, crops and similar attachments could break too.
            if (!adjacent.isAir() && !adjacent.isCollisionShapeFullBlock(level, at)) return false;
            if (face == Direction.DOWN && pos.getY() < p.getY() && adjacent.isAir()) return false;
        }
        return !Excavation.natural(state) || Excavation.adjacent(level, pos);
    }

    private static boolean placeable(ClientLevel level, LocalPlayer p, BlockPos base, BlockState state,
                                     ItemStack stack, Block held) {
        BlockPos at = base.above();
        if (!reachable(level, p, at) || !level.getBlockState(at).isAir()
                || !state.isFaceSturdy(level, base, Direction.UP) || state.canBeReplaced()
                || !p.getOffhandItem().isEmpty() || !p.mayUseItemAt(base, Direction.UP, stack)
                || stack.has(DataComponents.BLOCK_ENTITY_DATA)) return false;
        AABB cell = new AABB(at);
        BlockState placed = held.defaultBlockState();
        return (ordinary(level, at, placed) || placed.is(Blocks.CRAFTING_TABLE)
                || placed.is(Blocks.FURNACE) && stack.getComponentsPatch().isEmpty()) && placed.canSurvive(level, at)
                && !p.getBoundingBox().intersects(cell) && level.noCollision(cell)
                && level.getEntities(p, cell, Entity::isPickable).isEmpty();
    }

    public static void add(Minecraft mc, JsonObject out) {
        LocalPlayer p = mc.player;
        ClientLevel level = mc.level;
        ItemStack stack = p.getMainHandItem();
        Block held = !stack.isEmpty() && stack.getItem() instanceof BlockItem b ? b.getBlock() : null;
        out.addProperty("heldBlock", held == null ? "air" : BuiltInRegistries.BLOCK.getKey(held).getPath());
        out.addProperty("safeBreak", false);
        out.addProperty("canHarvest", false);
        out.addProperty("safePlace", false);
        out.addProperty("naturalLeaf", false);
        if (!(mc.hitResult instanceof BlockHitResult hit) || hit.getType() != HitResult.Type.BLOCK
                || hit.isInside() || hit.isWorldBorderHit() || !p.mayBuild() || !p.onGround()
                || p.getAbilities().flying || p.isUsingItem() || p.isPassenger()) return;
        BlockPos pos = hit.getBlockPos();
        if (!reachable(level, p, pos)) return;
        BlockState state = level.getBlockState(pos);
        if (!ordinary(level, pos, state) && !Excavation.grass(state)) return;
        if (state.is(BlockTags.LEAVES) && state.hasProperty(BlockStateProperties.PERSISTENT))
            out.addProperty("naturalLeaf", !state.getValue(BlockStateProperties.PERSISTENT));
        // Minecraft's normal crosshair can point through a fluid. Recast the
        // same ray with fluids included and require the exact same first face.
        Vec3 eye = p.getEyePosition();
        Vec3 end = eye.add(hit.getLocation().subtract(eye).scale(1.0005));
        BlockHitResult ray = level.clip(new ClipContext(eye, end, ClipContext.Block.OUTLINE,
                                                      ClipContext.Fluid.ANY, p));
        if (ray.getType() != HitResult.Type.BLOCK || !pos.equals(ray.getBlockPos())
                || ray.getDirection() != hit.getDirection()) return;
        // An entity may have crossed the sight line since the rendered hit.
        for (Entity entity : level.getEntities(p, new AABB(eye, end).inflate(.1), Entity::isPickable)) {
            AABB bounds = entity.getBoundingBox().inflate(.1);
            if (bounds.contains(eye) || bounds.clip(eye, end).isPresent()) return;
        }
        out.addProperty("safeBreak", removable(level, p, pos, state));
        out.addProperty("canHarvest", p.hasCorrectToolForDrops(state));
        if (held != null && hit.getDirection() == Direction.UP)
            out.addProperty("safePlace", placeable(level, p, pos, state, stack, held));
    }
}
