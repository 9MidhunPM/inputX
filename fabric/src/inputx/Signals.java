package inputx;

import com.google.gson.JsonArray;
import com.google.gson.JsonElement;
import com.google.gson.JsonNull;
import com.google.gson.JsonObject;
import java.util.ArrayList;
import java.util.Comparator;
import java.util.function.Predicate;
import net.minecraft.client.Minecraft;
import net.minecraft.client.multiplayer.ClientLevel;
import net.minecraft.client.player.LocalPlayer;
import net.minecraft.core.BlockPos;
import net.minecraft.core.registries.BuiltInRegistries;
import net.minecraft.tags.BlockTags;
import net.minecraft.world.entity.Entity;
import net.minecraft.world.entity.LivingEntity;
import net.minecraft.world.entity.player.Player;
import net.minecraft.world.item.ItemStack;
import net.minecraft.world.level.BlockGetter;
import net.minecraft.world.level.block.Blocks;
import net.minecraft.world.level.block.state.BlockState;
import net.minecraft.world.level.entity.EntityTypeTest;
import net.minecraft.world.level.material.Fluids;
import net.minecraft.world.phys.AABB;
import net.minecraft.world.phys.EntityHitResult;
import net.minecraft.world.phys.Vec3;

/** Small, read-only hints for the overlay and perception. No names, text, UUIDs or action authority. */
final class Signals {
    private static final String[] COMPASS = {"S", "SW", "W", "NW", "N", "NE", "E", "SE"};
    private static final int RANGE = 3;

    static JsonObject read(Minecraft mc, String blockHit) {
        LocalPlayer p = mc.player;
        ClientLevel level = mc.level;
        JsonObject o = new JsonObject();
        o.addProperty("schema", 1);
        o.addProperty("health", p.getHealth());
        o.addProperty("maxHealth", p.getMaxHealth());
        o.addProperty("food", p.getFoodData().getFoodLevel());
        o.addProperty("armor", p.getArmorValue());
        o.addProperty("air", Math.max(0, p.getAirSupply()));
        o.addProperty("maxAir", p.getMaxAirSupply());
        o.addProperty("onFire", p.isOnFire());
        o.addProperty("inWater", p.isInWater());
        o.addProperty("inLava", p.isInLava());
        o.addProperty("sprinting", p.isSprinting());
        o.addProperty("crouching", p.isCrouching());
        // Horizontal displacement over the previous tick, at nominal 20 ticks/sec.
        o.addProperty("speed", round(20 * Math.hypot(p.getX()-p.xOld, p.getZ()-p.zOld)));
        o.addProperty("bearing", COMPASS[Math.floorMod(Math.round(p.getYRot()/45f), 8)]);
        o.addProperty("dimension", level.dimension().identifier().getPath());
        o.addProperty("dayTime", Math.floorMod(level.getOverworldClockTime(), 24000));
        o.addProperty("weather", level.isThundering() ? "thunder" : level.isRaining() ? "rain" : "clear");
        o.add("durability", durability(p.getMainHandItem()));
        o.add("crosshair", crosshair(mc, blockHit));
        o.add("ahead", ahead(level, p));
        o.add("entities", visible(mc));
        return o;
    }

    private static double round(double value) {
        return Math.round(value * 100) / 100.0;
    }

    private static JsonElement durability(ItemStack stack) {
        if (!stack.isDamageableItem()) return JsonNull.INSTANCE;
        JsonObject o = new JsonObject();
        o.addProperty("max", stack.getMaxDamage());
        o.addProperty("remaining", Math.max(0, stack.getMaxDamage()-stack.getDamageValue()));
        return o;
    }

    private static JsonObject observation(String kind, String id, double distance) {
        JsonObject o = new JsonObject();
        o.addProperty("kind", kind);
        o.addProperty("id", id);
        o.addProperty("distance", round(distance));
        return o;
    }

    private static String type(Entity e) {
        return BuiltInRegistries.ENTITY_TYPE.getKey(e.getType()).getPath();
    }

    private static JsonElement crosshair(Minecraft mc, String blockHit) {
        if (mc.hitResult == null) return JsonNull.INSTANCE;
        double distance = mc.player.getEyePosition().distanceTo(mc.hitResult.getLocation());
        if (blockHit != null) return observation("block", blockHit, distance);
        if (mc.hitResult instanceof EntityHitResult hit) {
            Entity e = hit.getEntity();
            if (!(e instanceof Player) && e.isAlive() && !e.isInvisibleTo(mc.player))
                return observation("entity", type(e), distance);
        }
        return JsonNull.INSTANCE;
    }

    private static JsonArray visible(Minecraft mc) {
        LocalPlayer p = mc.player;
        Vec3 eye = p.getEyePosition();
        Vec3 forward = Vec3.directionFromRotation(p.getXRot(), p.getYRot());
        Vec3 right = Vec3.directionFromRotation(0, p.getYRot()+90);
        Vec3 up = right.cross(forward);
        double vertical = Math.tan(Math.toRadians(mc.gameRenderer.mainCamera().getFov() / 2.0));
        double horizontal = vertical * mc.getWindow().getWidth() / Math.max(1, mc.getWindow().getHeight());
        // Cap both the number of line-of-sight checks and the payload, even inside a crowded farm.
        var candidates = new ArrayList<LivingEntity>();
        mc.level.getEntities(EntityTypeTest.forClass(LivingEntity.class), p.getBoundingBox().inflate(12),
                e -> !(e instanceof Player) && e.isAlive() && !e.isInvisibleTo(p) && p.distanceToSqr(e) <= 144,
                candidates, 16);
        candidates.sort(Comparator.comparingDouble(p::distanceToSqr));
        JsonArray entities = new JsonArray();
        for (LivingEntity e : candidates) {
            Vec3 offset = e.getEyePosition().subtract(eye);
            double depth = forward.dot(offset), x = right.dot(offset);
            if (depth <= 0 || Math.abs(x) >= depth * horizontal || Math.abs(up.dot(offset)) >= depth * vertical
                    || !p.hasLineOfSight(e)) continue;
            JsonObject o = new JsonObject();
            o.addProperty("id", type(e));
            o.addProperty("distance", round(p.distanceTo(e)));
            o.addProperty("side", Math.abs(x) <= depth*horizontal/3 ? "center" : x < 0 ? "left" : "right");
            entities.add(o);
            if (entities.size() == 4) break;
        }
        return entities;
    }

    private static String hazard(BlockState state) {
        var fluid = state.getFluidState();
        if (fluid.is(Fluids.LAVA)) return "lava";
        if (fluid.is(Fluids.WATER)) return "water";
        if (!fluid.isEmpty()) return "hazard";
        if (state.is(BlockTags.FIRE)) return "fire";
        if (state.is(Blocks.MAGMA_BLOCK) || state.is(Blocks.POWDER_SNOW) || state.is(Blocks.CACTUS)
                || state.is(Blocks.WITHER_ROSE) || state.is(Blocks.SWEET_BERRY_BUSH)
                || state.is(BlockTags.ICE) || state.is(BlockTags.CAMPFIRES)) return "hazard";
        return null;
    }

    // A horizontal centerline probe only. Keep path and collision checks independent.
    private static JsonObject ahead(ClientLevel level, LocalPlayer player) {
        if (!player.onGround() || player.getAbilities().flying) return observation("unknown", "air", 0);
        int y = (int)Math.floor(player.getY()+.5);
        Vec3 start = new Vec3(player.getX(), y+.5, player.getZ());
        return probe(level, start, player.getYRot(), at ->
                level.getChunkSource().hasChunk(at.getX() >> 4, at.getZ() >> 4)
                && level.getWorldBorder().isWithinBounds(at));
    }

    static JsonObject probe(BlockGetter level, Vec3 start, float yaw, Predicate<BlockPos> loaded) {
        Vec3 direction = Vec3.directionFromRotation(0, yaw);
        Vec3 end = start.add(direction.scale(RANGE));
        BlockPos origin = BlockPos.containing(start);
        // traverseBlocks expands both ends. Inset slightly to avoid sampling behind
        // the player or past the range when starting exactly on a block boundary.
        Vec3 inset = direction.scale(1e-6);
        Vec3 finish = end.subtract(inset);
        return BlockGetter.traverseBlocks(start.add(inset), finish, level, (world, at) -> {
            if (origin.equals(at)) return null;
            double distance = new AABB(at).clip(start, end).map(start::distanceTo).orElse(0.0);
            if (!loaded.test(at)) return observation("unknown", "air", distance);
            return terrain(world, at, distance);
        }, world -> {
            BlockState floor = world.getBlockState(BlockPos.containing(finish).below());
            return observation("clear", Observe.block(floor), RANGE);
        });
    }

    private static boolean surface(BlockGetter level, BlockPos at, BlockState state) {
        return state.isCollisionShapeFullBlock(level, at) || state.is(Blocks.DIRT_PATH)
                || state.is(BlockTags.STAIRS) || state.is(BlockTags.SLABS);
    }

    private static JsonObject terrain(BlockGetter level, BlockPos at, double distance) {
        BlockState feet = level.getBlockState(at);
        String kind = hazard(feet);
        if (kind != null) return observation(kind, Observe.block(feet), distance);
        BlockPos above = at.above();
        BlockState head = level.getBlockState(above);
        kind = hazard(head);
        if (kind != null) return observation(kind, Observe.block(head), distance);
        if (!head.getCollisionShape(level, above).isEmpty())
            return observation("blocked", Observe.block(head), distance);
        if (!feet.getCollisionShape(level, at).isEmpty()) {
            BlockPos roof = above.above();
            BlockState ceiling = level.getBlockState(roof);
            boolean step = surface(level, at, feet) && hazard(ceiling) == null
                    && ceiling.getCollisionShape(level, roof).isEmpty();
            return observation(step ? "step" : "blocked", Observe.block(feet), distance);
        }
        BlockPos below = at.below();
        BlockState floor = level.getBlockState(below);
        kind = hazard(floor);
        if (kind != null) return observation(kind, Observe.block(floor), distance);
        if (floor.getCollisionShape(level, below).isEmpty()) return observation("drop", "air", distance);
        if (!surface(level, below, floor)) return observation("blocked", Observe.block(floor), distance);
        return null;
    }
}
