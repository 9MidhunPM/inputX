namespace InputX.Core;

public sealed partial class PlayVision
{
    private sealed class Interrupted(string message) : Exception(message);

    /// Each action is derived from the most recent verified view, never enqueued in advance.
    private sealed partial class Route(PlayVision owner,Frame first,VisualPlan target,CancellationToken token) : IDisposable
    {
        private readonly CameraCalibration camera=new();
        private Frame view=first;
        private VisualPlan plan=target;
        private int checkpoints,turns;
        private double Offset => plan.Anchor.U-.5;
        private bool Aligned => Math.Abs(Offset)<=CameraCalibration.Center;
        private static void Require(bool test,string reason)
        {
            if (!test) throw new Interrupted(reason);
        }

        private void Replace(Frame next)
        {
            view.Dispose();
            view=next;
        }

        private async Task Recheck()
        {
            var fresh=await owner.Capture(token).ConfigureAwait(false);
            if (!Scene.SameView(view,fresh,plan,owner.Now))
            {
                fresh.Dispose();
                throw new Interrupted("The view changed. Movement stopped.");
            }
            Replace(fresh);
        }

        private async Task<VisualDecision> Decide()
        {
            Require(++checkpoints<=4,"Visual check limit reached. Stopped.");
            await owner.Show("Checking the target…",view,plan,token);
            var result=await owner.Ask(view,plan.Target,plan.Anchor,token,plan.After).ConfigureAwait(false);
            if (result.Decision is not { } d || result.Problem!=Problem.None) throw new Interrupted(Failure(result.Problem));
            await Recheck().ConfigureAwait(false);
            Require(d.Visible>=.8 && d.SideConfidence>=.56 && d.Side!="unclear","I lost sight of the target.");
            bool consistent=d.Side switch
            {
                "center"=>Math.Abs(Offset)<=.085,
                "left"=>Offset<.01,
                "right"=>Offset>-.01,
                _=>false
            };
            Require(consistent,"The direction is uncertain. Stopped.");
            return d;
        }

        private async Task Step(GameStep step,string label)
        {
            owner.Check(token);
            await owner.Show(label,view,plan,token);
            if (owner.Now-view.Timestamp>170) await Recheck().ConfigureAwait(false);
            owner.Check(token);
            Require(view.Fresh(view.Lease,owner.Now),"I need a fresher view.");
            Require(await owner.Send(step,view.Timestamp,token).ConfigureAwait(false),"Movement limit or input check stopped the command.");
            owner.Check(token);
        }

        private async Task<SceneMotion> Observe(bool walking)
        {
            var next=await owner.Capture(token).ConfigureAwait(false);
            try
            {
                var movement=SceneMotion.Measure(view,next,plan,walking,token)
                    ?? throw new Interrupted("I lost sight of the target.");
                var updated=movement.Update(plan);
                Require(updated.Anchor.U is >.01 and <.99 && updated.Anchor.V is >.01 and <.99,"Target left the view.");
                owner.Check(token);
                Replace(next);
                plan=updated;
                return movement;
            }
            catch { next.Dispose(); throw; }
        }

        private async Task Face(VisualDecision decision)
        {
            if (Aligned) return;
            Require(decision.NextConfidence>=.55 &&
                (Offset>0 && decision.Next=="turn_right" || Offset<0 && decision.Next=="turn_left" ||
                Math.Abs(Offset)<.065 && decision.Side=="center" && decision.Next=="advance"),
                "I couldn’t verify a turn. Stopped.");
            // Once calibrated, finish closer to the centre line. A slight initial error
            // grows under perspective as the player moves towards the subject.
            while (true)
            {
                double previous=Offset;
                int x=camera.Nudge(previous);
                if (x==0 && Aligned) return;
                Require(++turns<=14 && x!=0,"Camera limit reached. Stopped.");
                await Step(new(null,new(x,0)),x>0 ? "Turning right…" : "Turning left…");
                var movement=await Observe(false);
                Require(camera.Accept(x,movement) && Math.Abs(Offset)<Math.Abs(previous)-.0005,
                    "Camera didn’t move as expected. Stopped.");
            }
        }

        public async Task<string> Execute()
        {
            try
            {
                var firstDecision=await Decide();
                if (plan.Kind is "approach" or "follow") return await Approach(firstDecision);
                if (plan.Kind!="face") return $"Located {plan.Target}. No movement.";
                await Face(firstDecision);
                await owner.Show("Checking alignment…",view,plan,token);
                return $"Aligned with {plan.Target}.";
            }
            catch (Interrupted stopped) { return stopped.Message; }
        }

        public void Dispose()=>view.Dispose();
    }

    private long Now=>clock.Milliseconds;
    private Tile? Interaction=>profile.Actions.SingleOrDefault(t=>t.Slot=="interact" && t.Verified &&
        t.Binding is {Valid:true,DurationMs:<=200});
    private Tile? Forward=>profile.Actions.SingleOrDefault(t=>t.Slot=="forward" && t.Verified &&
        t.Binding is {Mouse:false,Mode:"hold",DurationMs:>=100});
    private Task<bool> Send(GameStep step,long stamp,CancellationToken token)=>send(step,stamp,token);
    private Task Show(string text,Frame frame,VisualPlan plan,CancellationToken token)
    {
        Check(token);
        return present(text,frame,plan);
    }
}
