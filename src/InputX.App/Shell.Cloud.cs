using System.IO;
using System.Windows;
using System.Windows.Controls;
using InputX.Core;
using InputX.AI;
using static InputX.App.Ui;
using Frame=InputX.Core.Frame;

namespace InputX.App;

internal sealed partial class Shell
{
    private readonly IFrameSource frames;
    private readonly LunaPlanner? planner;
    private CancellationTokenSource? media;
    private Frame? picture;
    private long lastAnalysis;

    private void CancelMedia()
    {
        var pending=media;
        media=null;
        pending?.Cancel();
        pending?.Dispose();
        picture?.Dispose();
        picture=null;
    }

    private void StartCapture(Analysis operation)
    {
        CancelMedia();
        if (practiceOnly || selected==null || !targets.Matches(selected.Lease)) { ShowPage(WindowsTitle); return; }
        back=ControlsPage;
        Page(operation==Analysis.Discover ? "Read controls" : "Look at this scene",
            "Allow one local still of this window. Put the settings or scene in view first.",
            Card(Stack(Text(selected.Caption,22,Ink,true),Text("You can crop or hide private details before sharing. Nothing is uploaded yet."),
                Row(Btn("Capture this window",()=>Capture(operation),"picture",Tone.Primary),
                    Btn("Keep local",ControlsPage,"back")))));
    }

    private async void Capture(Analysis operation)
    {
        if (practiceOnly || selected==null || media!=null) return;
        var lease=selected.Lease;
        var job=media=new CancellationTokenSource();
        var token=job.Token;
        Page("Taking one picture","Capture on  ·  Only your chosen window",Btn("Cancel",ControlsPage,"close"));
        Tell("Disarmed  ·  Local capture");
        try
        {
            var result=await frames.CaptureAsync(lease,token);
            if (media!=job || token.IsCancellationRequested) { result.Dispose(); return; }
            picture=result;
            Tell("Capture off  ·  Local preview");
            Crop(operation);
        }
        catch (Exception) when (!token.IsCancellationRequested)
        {
            ControlsPage();
            Tell("Couldn’t read this window. Check its size or teach a button.");
        }
        catch (Exception) when (token.IsCancellationRequested) { }
    }

    private void Crop(Analysis operation)
    {
        if (picture==null) return;
        var frame=picture;
        var area=frame.Bounds;
        List<RectI> masks=[];
        bool mask=false;
        Pixel? corner=null;
        var photo=new ContentControl { HorizontalContentAlignment=HorizontalAlignment.Stretch };
        var prompt=Text("Tap two opposite corners around just the part you want to share.",17,Muted);
        void Draw()
        {
            photo.Content=Still.Surface(Still.Bitmap(frame,frame.Bounds,masks),PickCorner,corner,area);
        }
        void PickCorner(Pixel pt)
        {
            if (corner is Pixel start)
            {
                var region=Projection.Between(start,pt);
                if (region.Width>=4 && region.Height>=4)
                {
                    if (mask && masks.Count<24) masks.Add(region);
                    else if (!mask) area=region;
                    prompt.Text=mask ? "Hidden locally. Check the preview before sending." : "Only the outlined area will be included.";
                }
                else prompt.Text="Choose a larger area.";
                corner=null;
            }
            else { corner=pt; prompt.Text="Now touch the opposite corner."; }
            Draw();
        }
        void SelectTool(bool hide)
        {
            corner=null;
            mask=hide;
            prompt.Text=hide ? "Tap two corners to black out a private area." : "Tap two corners to select the crop.";
            Draw();
        }
        async void ReviewCrop()
        {
            if (media==null || picture!=frame || corner!=null) { Tell("Finish selecting the area first."); return; }
            var job=media;
            var image=Still.Bitmap(frame,area,masks);
            var request=operation==Analysis.Explain ? "Offer one clue. Leave the solution to me." : "";
            Page("Preparing your preview","Still local.",Btn("Cancel",ControlsPage,"close"));
            try
            {
                var png=await Task.Run(()=>Still.Png(image));
                if (media!=job) return;
                var approved=new Payload(operation,[],request,operation==Analysis.Explain?notes.Goal:"",[..png]);
                CloudReview(approved,answer=>
                {
                    if (answer.Discovery is { } rows) Diff(rows,approved);
                    else if (answer.Advice is { } advice) Explain(advice);
                },()=>Crop(operation));
            }
            catch
            {
                if (media==job) { Crop(operation); Tell("Choose a smaller area."); }
            }
        }
        Draw();
        back=ControlsPage;
        Page("Choose what to share","Capture off  ·  Picture on this PC",photo,prompt,
            Row(Btn("Crop",()=>SelectTool(false),"picture"),Btn("Hide area",()=>SelectTool(true),"close"),
                Btn("Reset",()=>Crop(operation),"undo"),Btn("Preview",ReviewCrop,"go",Tone.Primary)));
    }

    private void CloudReview(Payload p,Action<Answer> receive,Action change)
    {
        if (planner==null) return;
        back=change;
        var panel=Stack();
        if (!p.Png.IsEmpty) panel.Children.Add(Still.Preview(p,300));
        panel.Children.Add(Text(p.Text,16,Muted));
        var ready=planner.Available;
        var send=Btn("Send to GPT-6 Luna",()=>Send(p,receive,change),"go",Tone.Primary);
        send.IsEnabled=ready;
        panel.Children.Add(Text(ready ? "For consenting adults. Check that all text and pictures are safe to share. OpenAI data policies apply." :
            "Cloud help is off. Start with your own runtime API credential or use local controls.",17,Muted));
        panel.Children.Add(Row(send,Btn("Change",change,"edit"),Btn("Keep local",ControlsPage,"back")));
        if (!ready) panel.Children.Insert(0,Btn("Set up cloud access",CredentialPage,"key",Tone.Soft));
        Page("Ready to share?", $"One request to OpenAI  ·  {planner.Calls} of 40 used",Card(panel));
    }

    private async void Send(Payload p,Action<Answer> receive,Action change)
    {
        if (planner==null) return;
        var job=media??=new CancellationTokenSource();
        var token=job.Token;
        var context=selected;
        var revision=Map;
        if (context!=null && !targets.Matches(context.Lease)) { ControlsPage(); Tell("Window changed. Review again."); return; }
        back=ControlsPage;
        Page("Checking with Luna","One request. Input stays disarmed.",Btn("Cancel",ControlsPage,"close"));
        Tell("Cloud request active  ·  Stop to cancel");
        var start=clock.Milliseconds;
        var result=await Task.Run(()=>planner.PlanAsync(p.Approve(),token));
        if (media!=job || token.IsCancellationRequested) return;
        lastAnalysis=clock.Milliseconds-start;
        if (!ReferenceEquals(revision,Map) || context!=selected || context!=null && !targets.Matches(context.Lease))
        { ControlsPage(); Tell("Window or profile changed. The result was discarded."); return; }
        Tell($"Cloud off  ·  {planner.Calls} of 40 requests used");
        if (result.Problem==Problem.None) { receive(result); return; }
        string reason=result.Problem switch
        {
            Problem.Access=>"Check account access to GPT-6 Luna.",Problem.Limit=>"Request limit reached. Wait or continue locally.",
            Problem.Rejected=>"OpenAI rejected the request.",Problem.Timeout=>"The request timed out.",
            Problem.Invalid=>"Couldn’t verify the answer.",_=>"Cloud help is unavailable."
        };
        Page("Continue locally",reason,Row(Btn("My controls",ControlsPage,"controls",Tone.Primary),Btn("Change",change,"edit")));
    }

    private void Explain(Advice advice)
    {
        CancelMedia();
        back=Goals;
        Page("One clue","From Luna. Decide for yourself.",Card(Text(advice.Message,24,Ink,true),Tint),
            Row(Btn("My goal",Goals,"flag"),Btn("Controls",ControlsPage,"controls",Tone.Primary)));
    }
}
