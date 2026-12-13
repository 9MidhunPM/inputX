package inputx;

import com.google.gson.JsonObject;
import java.util.ArrayList;
import java.util.HashMap;
import java.util.List;
import java.util.Map;
import net.minecraft.SharedConstants;
import net.minecraft.core.BlockPos;
import net.minecraft.core.registries.BuiltInRegistries;
import net.minecraft.server.Bootstrap;
import net.minecraft.tags.BlockTags;
import net.minecraft.tags.TagLoader;
import net.minecraft.world.level.BlockGetter;
import net.minecraft.world.level.ClipContext;
import net.minecraft.world.level.block.Blocks;
import net.minecraft.world.level.block.LeavesBlock;
import net.minecraft.world.level.block.entity.BlockEntity;
import net.minecraft.world.level.block.state.BlockState;
import net.minecraft.world.level.material.FluidState;
import net.minecraft.world.phys.Vec3;
import net.minecraft.world.phys.shapes.CollisionContext;

/** Synthetic forest geometry with vanilla block shapes and ray casting. */
public final class VisibleTest implements BlockGetter {
    private final Map<BlockPos,BlockState> blocks = new HashMap<>();
    private final Vec3 eye = new Vec3(.5,1.62,.5);
    private final CollisionContext context = CollisionContext.empty();
    private int checks;

    public BlockState getBlockState(BlockPos p) { return blocks.getOrDefault(p,Blocks.AIR.defaultBlockState()); }
    public BlockEntity getBlockEntity(BlockPos p) { return null; }
    public FluidState getFluidState(BlockPos p) { return getBlockState(p).getFluidState(); }
    public int getHeight() { return 384; }
    public int getMinY() { return -64; }

    private void check(boolean ok, String label) {
        if (!ok) throw new AssertionError(label);
        checks++;
    }

    private void trunk(BlockPos base, int height) {
        for (int i = 0; i < height; i++) blocks.put(base.above(i),Blocks.SPRUCE_LOG.defaultBlockState());
    }

    private Vec3 aim(BlockPos base) {
        return Visible.treeAim(this,base,eye,context,end -> false);
    }

    private void crowded() {
        var forest = new ArrayList<Visible.Match>();
        var doors = new ArrayList<Visible.Match>();
        for (int i = 179; i >= 0; i--) {
            var data = new JsonObject();
            data.addProperty("index",i);
            double distance = i == 179 ? 2 : i == 178 ? 2.04 : i == 177 ? 2.06 : 12;
            forest.add(new Visible.Match(i,100,distance,data));
            doors.add(new Visible.Match(i,100,Double.POSITIVE_INFINITY,data));
        }
        var trees = Visible.results(forest);
        var landmarks = Visible.results(doors);
        check(trees.size() == 160 && landmarks.size() == 160,"Bound crowded frames");
        for (int i = 0; i < 160; i++) {
            check(trees.get(i).getAsJsonObject().get("index").getAsInt() == (i < 158 ? i : i+20),
                    "Preserve angle order including nearest and near tie");
            check(landmarks.get(i).getAsJsonObject().get("index").getAsInt() == i,"Centered doors");
        }
    }

    private void mixedForest() {
        var matches = new ArrayList<Visible.Match>();
        for (int i = 0; i < 200; i++) {
            var data = new JsonObject();
            data.addProperty("index",i);
            data.addProperty("id", i < 196 ? "oak_log" : "dark_oak_log");
            double distance = i == 196 ? 35 : i == 197 ? 24 : i == 198 ? 18.02 : i == 199 ? 18 : 1+i*.1;
            matches.add(new Visible.Match(i,100,distance,data));
        }
        var trees = Visible.results(matches);
        check(trees.size() == 160,"Bound mixed forest");
        check(trees.get(0).getAsJsonObject().get("index").getAsInt() == 0,"Closest oak");
        check(trees.get(157).getAsJsonObject().get("index").getAsInt() == 196,"Most centered dark oak");
        check(trees.get(158).getAsJsonObject().get("index").getAsInt() == 198,"Dark oak near tie");
        check(trees.get(159).getAsJsonObject().get("index").getAsInt() == 199,"Nearest dark oak");
    }

    private void ridge() {
        blocks.clear();
        Vec3 from = new Vec3(355.501,65.62,346.308);
        BlockPos base = new BlockPos(347,68,357);
        trunk(base,5);
        var leaves = Blocks.SPRUCE_LEAVES.defaultBlockState();
        BlockPos top = base.above(4);
        for (int i = 1; i <= 2; i++) {
            blocks.put(top.east(i),leaves.setValue(LeavesBlock.DISTANCE,i));
            blocks.put(top.east(i).above(),Blocks.SNOW.defaultBlockState());
        }
        for (int x = 346; x <= 351; x++) for (int y = 60; y < 84; y++)
            blocks.put(new BlockPos(x,y,352),Blocks.STONE.defaultBlockState());
        BlockPos edge = top.east(2);
        var center = clip(new ClipContext(from,Vec3.atCenterOf(edge),ClipContext.Block.OUTLINE,
                                          ClipContext.Fluid.ANY,context));
        check(getBlockState(center.getBlockPos()).is(Blocks.STONE),"Ridge blocks the leaf center");
        Vec3 aim = Visible.treeAim(this,base,from,context,end -> false);
        check(aim != null && BlockPos.containing(aim).equals(edge),"Exposed corner of snow-topped crown");
        var hit = clip(new ClipContext(from,aim,ClipContext.Block.OUTLINE,ClipContext.Fluid.ANY,context));
        check(hit.getBlockPos().equals(edge),"First hit is the actual visible leaf");
        check(Visible.treeAim(this,base,from,context,end -> true) == null,"Entity covers the exposed corner");
        blocks.remove(top.east());
        check(Visible.treeAim(this,base,from,context,end -> false) == null,"No disconnected corner");
        blocks.put(top.east(),leaves.setValue(LeavesBlock.DISTANCE,1));
        for (int y = 60; y < 84; y++) blocks.put(new BlockPos(352,y,352),Blocks.STONE.defaultBlockState());
        check(Visible.treeAim(this,base,from,context,end -> false) == null,"Ridge covers the entire crown");
    }

    private void test() {
        BlockPos far = new BlockPos(0,0,151);
        trunk(far,29);
        check(Visible.height(this,far) == 29,"Full giant spruce");
        check(aim(far).equals(Vec3.upFromBottomCenterOf(far,1.5)),"Reachable bark preferred");
        check(Visible.treeAim(this,far,eye,context,end -> true) == null,"Mob in front");
        check(Visible.treeAim(this,far,eye,context,end -> false,29,p -> p.y > 20).y > 20,
                "Upper trunk in frame with lower trunk below frame");
        check(Visible.treeAim(this,far,eye,context,end -> false,29,p -> false) == null,
                "Outside frame");
        for (int i = 0; i < 10; i++) blocks.put(new BlockPos(0,i,75),Blocks.SNOW_BLOCK.defaultBlockState());
        check(aim(far).y > 16,"Upper bark over snow ridge");
        for (int i = 10; i < 20; i++) blocks.put(new BlockPos(0,i,75),Blocks.STONE.defaultBlockState());
        check(aim(far) == null,"Whole tree behind ridge");
        blocks.clear();

        BlockPos tree = new BlockPos(0,0,70);
        trunk(tree,6);
        for (int i = 0; i < 4; i++) blocks.put(tree.north().above(i),Blocks.STONE.defaultBlockState());
        var leaves = Blocks.SPRUCE_LEAVES.defaultBlockState().setValue(LeavesBlock.DISTANCE,1);
        for (int i = 4; i < 7; i++) blocks.put(tree.north().above(i),leaves);
        Vec3 crown = aim(tree);
        check(crown != null && getBlockState(BlockPos.containing(crown)).is(Blocks.SPRUCE_LEAVES),
                "Only the adjoining crown is visible");
        check(Visible.treeAim(this,tree,eye,context,end -> true) == null,"Crown behind a mob");
        for (int i = 4; i < 7; i++) blocks.put(tree.north().above(i),leaves.setValue(LeavesBlock.PERSISTENT,true));
        check(aim(tree) == null,"Player-built leaf wall");
        for (int i = 4; i < 7; i++) blocks.put(tree.north().above(i),
                Blocks.OAK_LEAVES.defaultBlockState().setValue(LeavesBlock.DISTANCE,1));
        check(aim(tree) == null,"Neighboring tree of another species");
        for (int i = 4; i < 7; i++) {
            blocks.remove(tree.north().above(i));
            blocks.put(tree.north(3).above(i),leaves.setValue(LeavesBlock.DISTANCE,3));
        }
        check(aim(tree) == null,"Disconnected leaves do not reveal the hidden tree");
        blocks.clear();
        trunk(tree,6);
        trunk(tree.north(4),9);
        check(aim(tree) == null,"A nearer trunk occludes the same-species tree");
    }

    private void tracking() {
        blocks.clear();
        var pin = new Terrain.TreeTrack();
        BlockPos tree = new BlockPos(10,0,70);
        trunk(tree, 6);
        var hidden = new JsonObject();
        hidden.addProperty("visible", false);
        pin.observe(this, tree, false, hidden);
        check(!hidden.has("id"), "Never identify a new hidden target");
        var seen = new JsonObject();
        pin.observe(this, tree, true, seen);
        check(seen.get("height").getAsInt() == 6, "Measure visible trunk");
        pin.observe(this, tree, false, hidden);
        check(hidden.get("tracked").getAsBoolean() && !hidden.get("visible").getAsBoolean()
                && hidden.get("id").getAsString().equals("spruce_log")
                && hidden.get("height").getAsInt() == 6, "Hidden identity, no invented sight");
        hidden = new JsonObject();
        blocks.remove(tree.above(5));
        pin.observe(this, tree, false, hidden);
        trunk(tree, 6);
        pin.observe(this, tree, false, hidden);
        check(!hidden.has("tracked"), "Changed or restored trunk requires new visible selection");
        pin.observe(this, tree, true, seen);
        trunk(tree.east(), 6);
        pin.observe(this, tree.east(), false, hidden);
        check(!hidden.has("tracked"), "No neighboring substitution");
        pin.observe(this, tree, true, seen);
        pin.clear();
        pin.observe(this, tree, false, hidden);
        check(!hidden.has("tracked"), "No tracking across reset");
        blocks.remove(tree.above());
        pin.observe(this, tree, true, seen);
        check(seen.get("height").getAsInt() == 1, "A visible stump reports the lost height");
        pin.observe(this, tree, false, hidden);
        check(!hidden.has("tracked"), "No tracking from a stump");
    }

    public static void main(String[] args) {
        SharedConstants.tryDetectVersion();
        Bootstrap.bootStrap();
        var registry = BuiltInRegistries.BLOCK;
        registry.prepareTagReload(new TagLoader.LoadResult<>(registry.key(),Map.of(
                BlockTags.LOGS,List.of(registry.wrapAsHolder(Blocks.SPRUCE_LOG)),
                BlockTags.LEAVES,List.of(registry.wrapAsHolder(Blocks.SPRUCE_LEAVES),
                        registry.wrapAsHolder(Blocks.OAK_LEAVES))))).apply();
        var test = new VisibleTest();
        test.test();
        test.ridge();
        test.crowded();
        test.mixedForest();
        test.tracking();
        System.out.println("InputX visible tree checks passed (" + test.checks + ")");
    }
}
