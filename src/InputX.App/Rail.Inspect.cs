using InputX.Core;
using InputX.Windows;
using System.Windows;
using System.Windows.Controls;
using static InputX.App.Ui;
using Frame=InputX.Core.Frame;

namespace InputX.App;

internal sealed partial class Rail
{
    private void AskInspect()
    {
        if (!session.Armed || session.Holding) return;
        Panel("Inspect a picture without a click.",
            Text("Allow a local still of the chosen window and a fresh check when you confirm a target. The game may keep moving."),
            Key("capture","Take a look","picture",Inspect,Tone.Primary),CancelButton());
    }

    private void Inspect()
    {
        if (!session.Armed || !session.Foreground) { Halt("Focus lost."); return; }
        long gen=session.Generation;
        Panel("Capturing your window locally…",CancelButton());
        Run(async token=>
        {
            var still=await services.Frames.CaptureAsync(session.Lease,token);
            try { await ReadyForResult(token,gen); }
            catch { still.Dispose(); throw; }
            view?.Dispose();
            view=still;
            ShowScene(still);
        },true);
    }

    private void ShowScene(Frame still)
    {
        marker=null;
        var image=Still.Surface(Still.Bitmap(still,still.Bounds,[]));
        var region=(Canvas)image.Child;
        var hit=new SurfaceHit("scene",false,false);
        region.Tag=hit;
        actions["scene"]=new(hit,()=>
        {
            if (still.Bounds.Contains((int)sceneTap.X,(int)sceneTap.Y))
                SelectPoint(new((int)sceneTap.X,(int)sceneTap.Y));
        });
        Panel("Tap a target in this picture.",image,
            Key("grid","Choose by grid","controls",()=>GridRows(still.Bounds)),Key("again","New picture","refresh",Inspect),CancelButton());
    }

    private void GridRows(RectI box,int depth=0)
    {
        if (view==null) return;
        var options=Stack(Still.Surface(Still.Bitmap(view,box,[])));
        for(int r=0;r<3;r++)
        {
            int row=r;
            options.Children.Add(Key("row"+row,new[]{"Top","Middle","Bottom"}[row],new[]{"up","custom","down"}[row],()=>GridColumns(box,row,depth)));
        }
        Panel("Choose a row.",options,CancelButton());
    }

    private void GridColumns(RectI box,int row,int depth)
    {
        if (view==null) return;
        var rowBox=PointGrid.Cell(box,row,0) with { Width=box.Width };
        var columns=Columns(3);
        for(int c=0;c<3;c++)
        {
            int column=c;
            var cell=PointGrid.Cell(box,row,column);
            columns.Children.Add(Key("col"+column,new[]{"Left","Centre","Right"}[column],new[]{"left","custom","right"}[column],()=>
            {
                if (view==null) return;
                var choices=Stack(Still.Surface(Still.Bitmap(view,cell,[])),
                    Key("target","Choose here","check",()=>SelectPoint(PointGrid.Center(cell)),Tone.Primary));
                if (depth<2 && cell.Width>=9 && cell.Height>=9)
                    choices.Children.Add(Key("zoom","Zoom in","inspect",()=>GridRows(cell,depth+1)));
                Panel("Check your selection.",choices,Key("gridback","Change","edit",()=>GridRows(box,depth)),CancelButton());
            },tile:true));
        }
        Panel("Choose a column.",Still.Surface(Still.Bitmap(view,box,[]),box:rowBox),columns,
            Key("rowback","Change row","edit",()=>GridRows(box,depth)),CancelButton());
    }

    private void SelectPoint(Pixel pt)
    {
        marker=pt;
        alternativePage=0;
        ChooseAction(null);
    }

    private static RectI Region(Frame frame,Pixel at) =>
        PointGrid.Around(frame.Bounds,at,Math.Clamp(frame.Width/3,180,600),Math.Clamp(frame.Height/3,110,340));

    private static Viewbox Detail(Frame frame,Pixel at)
    {
        var area=Region(frame,at);
        return Still.Surface(Still.Bitmap(frame,area,[]),marker:new(at.X-area.X,at.Y-area.Y));
    }

    private void Ask(Analysis task)
    {
        if (services.Planner is not {Available:true} planner || !session.Armed) return;
        var gen=session.Generation;
        var crop=view!=null && marker is Pixel at ? Region(view,at) : (RectI?)null;
        var still=view!=null && crop.HasValue ? Still.Bitmap(view,crop.Value,[]) : null;
        var mark=marker is Pixel pt && crop is RectI area && task==Analysis.Suggest ?
            new Mark((pt.X-area.X+.5)/area.Width,(pt.Y-area.Y+.5)/area.Height) : null;
        Panel("Preparing a local preview.",CancelButton());
        Run(async token=>
        {
            byte[] image=still==null ? [] : await Task.Run(()=>Still.Png(still),token);
            await ReadyForResult(token,gen);
            var ask=transcript.Length!=0 ? transcript : "What can I do at the marked point? Offer just one option.";
            var payload=new Payload(task,task==Analysis.Suggest ? profile.Actions : [],task==Analysis.Suggest ? ask : "",
                task==Analysis.Suggest ? notes.Goal : "",[..image],mark);
            var preview=Stack();
            if (!payload.Png.IsEmpty) preview.Children.Add(Still.Preview(payload,190));
            preview.Children.Add(Text(payload.Text,16,Muted));
            preview.Children.Add(Text("Send this to OpenAI? Adults only. Check for private details.",17,Ink,true));
            preview.Children.Add(Key("send","Send to GPT-6 Luna","go",()=>Analyse(payload),Tone.Primary));
            preview.Children.Add(Key("local","Keep local","back",()=>ChooseAction(null)));
            preview.Children.Add(CancelButton());
            Panel($"Cloud preview  ·  {planner.Calls}/40 used",preview);
        });
    }

    private void Analyse(Payload payload)
    {
        if (services.Planner==null || !session.Armed) return;
        var gen=session.Generation;
        Panel("Checking with Luna…",CancelButton());
        Run(async token=>
        {
            var answer=await Task.Run(()=>services.Planner.PlanAsync(payload.Approve(),token),token);
            await ReadyForResult(token,gen);
            if (answer.Problem!=Problem.None)
            {
                ChooseAction(null);
                Say("No verified answer. Choose locally.");
                return;
            }
            if (answer.Discovery is Discovery page)
            {
                var tile=page.Rows.Length==1 ? Communication.Prompt(page.Rows[0],profile.Actions) : null;
                if (tile==null)
                {
                    Panel("Prompt and controls don’t match. Check the binding.",Key("return","Review controls","edit",()=>{session.Stop("Review"); Close();}),CancelButton());
                    return;
                }
                Propose(tile,page.Rows[0].Evidence);
                return;
            }
            if (answer.Advice is { Kind:"suggest" } suggestion)
            {
                var tile=profile.Actions.Single(a=>a.Id==suggestion.ActionId);
                Propose(tile,suggestion.Message+"  "+suggestion.Evidence);
                return;
            }
            Panel("Luna  ·  no action proposed",Text(answer.Advice?.Message??"Choose a picture."),
                Key("alter","Change","edit",()=>ChooseAction(null)),CancelButton());
        });
    }
}
