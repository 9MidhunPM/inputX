package inputx;

import com.google.gson.JsonArray;
import com.google.gson.JsonObject;
import java.util.ArrayList;
import java.lang.ref.WeakReference;
import net.minecraft.client.Minecraft;
import net.minecraft.core.component.DataComponents;
import net.minecraft.core.registries.BuiltInRegistries;
import net.minecraft.world.InteractionHand;
import net.minecraft.world.entity.EntityTypes;
import net.minecraft.world.entity.LivingEntity;
import net.minecraft.world.entity.Mob;
import net.minecraft.world.item.ItemStack;
import net.minecraft.world.level.GameType;
import net.minecraft.world.level.entity.EntityTypeTest;
import net.minecraft.world.phys.EntityHitResult;

/** The crosshair alone can select a mob. Tracking can never authorize an action. */
final class Animal {
    static final AnimalPin<Mob> pin = new AnimalPin<>();
    private static WeakReference<Mob> observed = new WeakReference<>(null);
    private static WeakReference<Mob> last = new WeakReference<>(null);
    private static long observedAt, lastAt;
    private static int slot;
    private static ItemStack held;

    private static boolean gameplay(Minecraft mc) {
        if (!LocalView.available(mc)) return false;
        var player = mc.player;
        return player.gameMode() == GameType.SURVIVAL && player.onGround()
                && !player.isPassenger() && !player.isHandsBusy() && !player.isUsingItem()
                && !player.isInWater() && !player.isInLava() && !player.isOnFire()
                && !player.getAbilities().flying && !player.isSprinting()
                && !mc.options.keyAttack.isDown() && !mc.gameMode.isDestroying();
    }

    static void reset() {
        pin.clear();
        observed.clear();
        last.clear();
        held = null;
    }

    static JsonObject lock(Minecraft mc, long tick, long requested, int entity, int stamp) {
        JsonObject out = new JsonObject();
        // Pinning never reuses permission from a preceding crosshair sample.
        observed.clear();
        last.clear();
        held = null;
        var current = mc.level.getEntity(entity);
        out.addProperty("locked", pin.lock(tick, requested, entity, stamp,
                current instanceof Mob mob && mob.isAlive() && !mob.isRemoved() ? mob : null));
        return out;
    }

    static boolean eligible(Minecraft mc, Mob mob) {
        var type = mob.getType();
        return (type == EntityTypes.COW || type == EntityTypes.PIG
                || type == EntityTypes.SHEEP || type == EntityTypes.CHICKEN)
                && mob.level() == mc.level && !mob.isRemoved() && !mob.isBaby()
                && !mob.hasCustomName() && !mob.isLeashed() && !mob.isSaddled()
                && !mob.isPassenger() && !mob.isVehicle() && !mob.isInvisibleTo(mc.player)
                && !mob.isInvulnerable() && !mc.player.isAlliedTo(mob);
    }

    private static Mob selected(Minecraft mc) {
        if (!(mc.hitResult instanceof EntityHitResult hit) || !(hit.getEntity() instanceof Mob mob)
                || !eligible(mc,mob) || !mob.isAlive() || !mob.isPickable() || !mob.isAttackable()
                || !mc.player.isWithinEntityInteractionRange(mob,0) || !mc.player.hasLineOfSight(mob)
                || mc.level.getEntity(mob.getId()) != mob) return null;
        return mob;
    }

    private static boolean ready(Minecraft mc, Mob mob) {
        var player = mc.player;
        ItemStack stack = player.getMainHandItem();
        return !stack.has(DataComponents.PIERCING_WEAPON) && !stack.has(DataComponents.ATTACK_RANGE)
                && stack.isItemEnabled(mc.level.enabledFeatures())
                && !player.cannotAttackWithItem(stack,0) && player.getAttackStrengthScale(0) >= 1
                && mob.hurtTime <= 0
                && mc.level.getEntities(player, mob.getBoundingBox().inflate(1.5),
                        e -> e != mob && e instanceof LivingEntity && e.isAlive()).isEmpty();
    }

    static JsonObject describe(Mob mob) {
        var out = new JsonObject();
        var center = mob.getBoundingBox().getCenter();
        out.addProperty("id", BuiltInRegistries.ENTITY_TYPE.getKey(mob.getType()).getPath());
        out.addProperty("entity", mob.getId());
        out.addProperty("stamp", System.identityHashCode(mob));
        out.addProperty("health", mob.getHealth());
        out.addProperty("dead", mob.isDeadOrDying());
        out.addProperty("x", center.x);
        out.addProperty("y", center.y);
        out.addProperty("z", center.z);
        return out;
    }

    /** Guidance only. Seeing a mob here never grants permission to interact. */
    static JsonObject visible(Minecraft mc, long tick) {
        pin.begin(tick);
        JsonObject out = Terrain.read(mc, new String[]{"terrain"});
        Livestock.add(mc, out);
        JsonArray list = new JsonArray();
        out.add("livestock", list);
        var player = mc.player;
        // The route controller still needs sight checks during a jump.
        if (player.gameMode() != GameType.SURVIVAL || player.isPassenger() || player.getAbilities().flying)
            return out;
        var candidates = new ArrayList<Mob>();
        mc.level.getEntities(EntityTypeTest.forClass(Mob.class), player.getBoundingBox().inflate(12),
                mob -> mob.isAlive() && player.distanceToSqr(mob) <= 144 && eligible(mc, mob),
                candidates, 24);
        var frustum = mc.gameRenderer.mainCamera().getCullFrustum();
        for (Mob mob : candidates) {
            var center = mob.getBoundingBox().getCenter();
            if (frustum.pointInFrustum(center.x, center.y, center.z) && player.hasLineOfSight(mob)) {
                list.add(describe(mob));
                pin.offer(mob.getId(), mob);
            }
        }
        return out;
    }

    /** Only the previously selected, still visible animal, including its death animation. */
    static void track(Minecraft mc, JsonObject out, long tick) {
        Mob target = pin.target();
        if (target != null && target.level() == mc.level && mc.level.getEntity(target.getId()) == target) {
            JsonObject current = Livestock.pinned(mc,out,target);
            if (current != null) {
                out.add("pinnedAnimal",current);
                pin.sighted(tick);
            }
        }
        Mob mob = last.get();
        if (mob == null || System.nanoTime()-lastAt > 6_000_000_000L || !gameplay(mc)
                || !eligible(mc,mob) || mc.level.getEntity(mob.getId()) != mob
                || mc.player.distanceToSqr(mob) > 49 || !mc.player.hasLineOfSight(mob)) return;
        var c = mob.getBoundingBox().getCenter();
        if (target == mob ? out.has("pinnedAnimal")
                : mc.gameRenderer.mainCamera().getCullFrustum().pointInFrustum(c.x,c.y,c.z))
            out.add("trackedAnimal",describe(mob));
    }

    static JsonObject read(Minecraft mc, long tick) {
        pin.begin(tick);
        JsonObject out = Observe.read(mc,"state");
        observed.clear();
        boolean allowed = gameplay(mc);
        out.addProperty("animalMode",allowed);
        if (!allowed) return out;
        Mob mob = selected(mc);
        out.addProperty("entityHit",mc.hitResult instanceof EntityHitResult);
        if (mob == null) return out;
        pin.offer(mob.getId(), mob);
        out.add("animal",describe(mob));
        if ((pin.target() == null || pin.target() == mob) && ready(mc,mob)) {
            observed = new WeakReference<>(mob);
            observedAt = System.nanoTime();
            slot = mc.player.getInventory().getSelectedSlot();
            held = mc.player.getMainHandItem().copy();
            out.addProperty("ready",true);
        }
        return out;
    }

    /** One ordinary client action. Never queue another action or change items. */
    static JsonObject interact(Minecraft mc, int entity) {
        JsonObject out = new JsonObject();
        Mob mob = observed.get();
        observed.clear();
        boolean ok = mob != null && (pin.target() == null || pin.target() == mob)
                && entity == mob.getId() && System.nanoTime()-observedAt < 185_000_000L
                && gameplay(mc) && selected(mc) == mob && ready(mc,mob)
                && slot == mc.player.getInventory().getSelectedSlot()
                && ItemStack.isSameItemSameComponents(held, mc.player.getMainHandItem());
        out.addProperty("sent",ok);
        if (ok) {
            mc.gameMode.attack(mc.player,mob);
            mc.player.swing(InteractionHand.MAIN_HAND,held.getAttackAnimation(),false);
            last = new WeakReference<>(mob);
            lastAt = System.nanoTime();
        }
        held = null;
        return out;
    }
}
