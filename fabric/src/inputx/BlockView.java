package inputx;

import com.google.gson.JsonObject;
import java.util.Locale;
import java.util.Set;
import java.util.function.Predicate;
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
import net.minecraft.world.level.BlockGetter;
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

    enum Reason {
        OK, NO_TARGET, INSIDE, BORDER, PERMISSION, AIRBORNE, FLYING, BUSY, PASSENGER,
        UNLOADED, OUT_OF_REACH, PROTECTED, FLUID, FALLING, OCCLUDED, ENTITY,
        FOOTPRINT, UNBREAKABLE, ATTACHMENT, UNSUPPORTED, HAZARD,
        NO_BLOCK, WRONG_FACE, OCCUPIED, OFFHAND, COLLISION;

        final String code = name().toLowerCase(Locale.ROOT);
    }

    static void report(JsonObject out, Reason breaking, Reason placing) {
        out.addProperty("safeBreak", breaking == Reason.OK);
        out.addProperty("safePlace", placing == Reason.OK);
        out.addProperty("breakReason", breaking.code);
        out.addProperty("placeReason", placing.code);
    }

    private static boolean loaded(ClientLevel level, BlockPos pos) {
        return level.isInWorldBounds(pos) && level.getWorldBorder().isWithinBounds(pos)
                && level.getChunkSource().hasChunk(pos.getX() >> 4, pos.getZ() >> 4);
    }

    // Range is measured to the nearest point of the cube. Footprint checks
    // below use independent bounding boxes, not a minimum interaction range.
    static Reason reach(boolean loaded, double distanceSquared, double limit) {
        if (!loaded) return Reason.UNLOADED;
        return distanceSquared <= limit * limit ? Reason.OK : Reason.OUT_OF_REACH;
    }

    /** The hit can move to another face or through a gap immediately after a click. */
    public static String inspect(Minecraft mc, int x, int y, int z) {
        BlockPos pos = new BlockPos(x, y, z);
        if (reach(loaded(mc.level, pos), new AABB(pos).distanceToSqr(mc.player.getEyePosition()),
                Math.min(6, mc.player.blockInteractionRange())) != Reason.OK)
            throw new IllegalArgumentException("Out of reach");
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

    static Reason targetKind(BlockGetter level, BlockPos pos, BlockState state, boolean ordinary) {
        // The crafting grid belongs to the player and only exists while its
        // screen is open. Never extend this exception to storage or furnaces.
        if (ordinary || Excavation.grass(state) || state.is(Blocks.CRAFTING_TABLE)) return Reason.OK;
        if (!state.getFluidState().isEmpty()) return Reason.FLUID;
        if (state.getBlock() instanceof Fallable) return Reason.FALLING;
        if (state.getDestroySpeed(level, pos) < 0) return Reason.UNBREAKABLE;
        return Reason.PROTECTED;
    }

    static Reason removable(BlockGetter level, BlockPos pos, BlockState state, AABB player, double feetY,
                            Predicate<BlockPos> loaded, Predicate<AABB> occupied) {
        AABB cell = new AABB(pos);
        if (state.getDestroySpeed(level, pos) < 0) return Reason.UNBREAKABLE;
        // Only actual contact with the supporting top face matters. A wall
        // touching the side of the player or a block overhead is fair game.
        if (Math.abs(player.minY - cell.maxY) <= 1e-5
                && player.maxX > cell.minX && player.minX < cell.maxX
                && player.maxZ > cell.minZ && player.minZ < cell.maxZ
                && state.isCollisionShapeFullBlock(level, pos)) return Reason.FOOTPRINT;
        if (occupied.test(cell.inflate(.01, .1, .01))) return Reason.ENTITY;
        for (Direction face : Direction.values()) {
            BlockPos at = pos.relative(face);
            if (!loaded.test(at)) return Reason.UNLOADED;
            BlockState adjacent = level.getBlockState(at);
            if (!adjacent.getFluidState().isEmpty()) return Reason.FLUID;
            if (adjacent.hasBlockEntity()) return Reason.PROTECTED;
            if (face == Direction.UP && adjacent.getBlock() instanceof Fallable) return Reason.FALLING;
            if (face.getAxis().isHorizontal() && (Excavation.grass(adjacent)
                    || adjacent.is(BlockTags.FLOWERS) && !adjacent.is(Blocks.WITHER_ROSE))) continue;
            // Removing soil may also dislodge wild grass or leaf litter.
            // Keep crops, planted saplings, flowers and attachments protected.
            if (face == Direction.UP && Excavation.grass(adjacent) && Excavation.soil(state)) continue;
            if (Excavation.grass(state) && adjacent.is(state.getBlock())) continue;
            // Signs, torches, crops and similar attachments could break too.
            if (!adjacent.isAir() && !adjacent.isCollisionShapeFullBlock(level, at)) return Reason.ATTACHMENT;
            if (face == Direction.DOWN && pos.getY() < feetY && adjacent.isAir()) return Reason.UNSUPPORTED;
        }
        if ((Excavation.natural(state) || state.is(Blocks.CRAFTING_TABLE)) && !Excavation.adjacent(level, pos))
            return Reason.HAZARD;
        return Reason.OK;
    }

    static Reason placementBase(BlockGetter level, BlockPos base, BlockState state) {
        BlockState above = level.getBlockState(base.above());
        if (!above.isAir()) return above.getFluidState().isEmpty() ? Reason.OCCUPIED : Reason.FLUID;
        if (!state.isFaceSturdy(level, base, Direction.UP) || state.canBeReplaced()) return Reason.UNSUPPORTED;
        return Reason.OK;
    }

    static Reason placementSpace(AABB cell, AABB player, Predicate<AABB> clear, Predicate<AABB> occupied) {
        if (player.intersects(cell)) return Reason.FOOTPRINT;
        if (!clear.test(cell)) return Reason.COLLISION;
        return occupied.test(cell) ? Reason.ENTITY : Reason.OK;
    }

    private static Reason placeable(ClientLevel level, LocalPlayer p, BlockPos base, BlockState state,
                                    ItemStack stack, Block held, double limit, JsonObject out) {
        BlockPos at = base.above();
        AABB cell = new AABB(at);
        double distanceSquared = cell.distanceToSqr(p.getEyePosition());
        out.addProperty("placeDistance", Math.sqrt(distanceSquared));
        Reason range = reach(loaded(level, at), distanceSquared, limit);
        if (range != Reason.OK) return range;
        Reason support = placementBase(level, base, state);
        if (support != Reason.OK) return support;
        if (!p.getOffhandItem().isEmpty()) return Reason.OFFHAND;
        if (!p.mayUseItemAt(base, Direction.UP, stack)) return Reason.PERMISSION;
        if (stack.has(DataComponents.BLOCK_ENTITY_DATA)) return Reason.PROTECTED;
        BlockState placed = held.defaultBlockState();
        if (!(ordinary(level, at, placed) || placed.is(Blocks.CRAFTING_TABLE)
                || placed.is(Blocks.FURNACE) && stack.getComponentsPatch().isEmpty()))
            return placed.getBlock() instanceof Fallable ? Reason.FALLING : Reason.PROTECTED;
        if (!placed.canSurvive(level, at)) return Reason.UNSUPPORTED;
        return placementSpace(cell, p.getBoundingBox(), level::noCollision,
                area -> !level.getEntities(p, area, Entity::isPickable).isEmpty());
    }

    private static Reason target(ClientLevel level, LocalPlayer p, BlockHitResult hit, double limit, JsonObject out) {
        BlockPos pos = hit.getBlockPos();
        Vec3 eye = p.getEyePosition();
        double distanceSquared = new AABB(pos).distanceToSqr(eye);
        out.addProperty("targetDistance", Math.sqrt(distanceSquared));
        if (hit.isInside()) return Reason.INSIDE;
        if (hit.isWorldBorderHit()) return Reason.BORDER;
        if (!p.mayBuild()) return Reason.PERMISSION;
        if (!p.onGround()) return Reason.AIRBORNE;
        if (p.getAbilities().flying) return Reason.FLYING;
        if (p.isUsingItem()) return Reason.BUSY;
        if (p.isPassenger()) return Reason.PASSENGER;
        Reason range = reach(loaded(level, pos), distanceSquared, limit);
        if (range != Reason.OK) return range;
        BlockState state = level.getBlockState(pos);
        Reason kind = targetKind(level, pos, state, ordinary(level, pos, state));
        if (kind != Reason.OK) return kind;
        if (state.is(BlockTags.LEAVES) && state.hasProperty(BlockStateProperties.PERSISTENT))
            out.addProperty("naturalLeaf", !state.getValue(BlockStateProperties.PERSISTENT));
        // Minecraft's normal crosshair can point through a fluid. Recast the
        // same ray with fluids included and require the exact same first face.
        Vec3 end = eye.add(hit.getLocation().subtract(eye).scale(1.0005));
        BlockHitResult ray = level.clip(new ClipContext(eye, end, ClipContext.Block.OUTLINE,
                                                      ClipContext.Fluid.ANY, p));
        if (ray.getType() != HitResult.Type.BLOCK || !pos.equals(ray.getBlockPos())
                || ray.getDirection() != hit.getDirection()) {
            if (ray.getType() == HitResult.Type.BLOCK && loaded(level, ray.getBlockPos())
                    && !level.getFluidState(ray.getBlockPos()).isEmpty()) return Reason.FLUID;
            return Reason.OCCLUDED;
        }
        // An entity may have crossed the sight line since the rendered hit.
        for (Entity entity : level.getEntities(p, new AABB(eye, end).inflate(.1), Entity::isPickable)) {
            AABB bounds = entity.getBoundingBox().inflate(.1);
            if (bounds.contains(eye) || bounds.clip(eye, end).isPresent()) return Reason.ENTITY;
        }
        return Reason.OK;
    }

    public static void add(Minecraft mc, JsonObject out) {
        LocalPlayer p = mc.player;
        ClientLevel level = mc.level;
        ItemStack stack = p.getMainHandItem();
        Block held = !stack.isEmpty() && stack.getItem() instanceof BlockItem b ? b.getBlock() : null;
        double limit = Math.min(6, p.blockInteractionRange());
        out.addProperty("reachLimit", limit);
        out.addProperty("heldBlock", held == null ? "air" : BuiltInRegistries.BLOCK.getKey(held).getPath());
        out.addProperty("canHarvest", false);
        out.addProperty("naturalLeaf", false);
        if (!(mc.hitResult instanceof BlockHitResult hit) || hit.getType() != HitResult.Type.BLOCK) {
            Reason reason = mc.hitResult != null && mc.hitResult.getType() == HitResult.Type.ENTITY
                    ? Reason.ENTITY : Reason.NO_TARGET;
            report(out, reason, reason);
            return;
        }
        Reason check = target(level, p, hit, limit, out);
        if (check != Reason.OK) {
            report(out, check, check);
            return;
        }
        BlockPos pos = hit.getBlockPos();
        BlockState state = level.getBlockState(pos);
        Reason breaking = removable(level, pos, state, p.getBoundingBox(), p.getY(), at -> loaded(level, at),
                area -> !level.getEntities(p, area, Entity::isPickable).isEmpty());
        out.addProperty("canHarvest", p.hasCorrectToolForDrops(state));
        Reason placing = state.is(Blocks.CRAFTING_TABLE) ? Reason.PROTECTED
                : held == null ? Reason.NO_BLOCK : hit.getDirection() != Direction.UP ? Reason.WRONG_FACE
                : placeable(level, p, pos, state, stack, held, limit, out);
        report(out, breaking, placing);
    }
}
