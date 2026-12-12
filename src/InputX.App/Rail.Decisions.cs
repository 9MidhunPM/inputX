using InputX.Core;
using InputX.Windows;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Threading;
using static InputX.App.Ui;
using Frame = InputX.Core.Frame;

namespace InputX.App;

internal sealed partial class Rail
{
    private CancellationTokenSource? work;
    private bool choosing, speaking;
    private readonly SpeechGate speech=new();
    private Frame? view;
    private Pixel? marker;
    private Point sceneTap;
    private Tile? proposal;
    private Request context;
    private int alternativePage;
    private string transcript="";
    private Action? changeChoice;
    private bool HasCloud => services.Planner?.Available==true;

    private void ClearChoice()
    {
        var previous=work;
        work=null;
        previous?.Cancel();
        previous?.Dispose();
        speech.Cancel();
        session.Cancel();
        choosing=false;
        transcript="";
        proposal=null;
        alternativePage=0;
        marker=null;
        changeChoice=null;
        view?.Dispose();
        view=null;
    }

    private void Panel(string note,params UIElement[] elements)
    {
        choosing=true;
        surface?.Reset();
        tiles.Visibility=support.Visibility=tools.Visibility=Visibility.Collapsed;
        extra.Children.Clear();
        foreach(var element in elements) extra.Children.Add(element);
        reader.ScrollToTop();
        Say(note);
    }

    private void CancelChoice()
    {
        Render();
        Say("Cancelled. Choose when you’re ready.");
    }

    private async void Run(Func<CancellationToken,Task> job,bool capture=false)
    {
        var old=work;
        var current=work=new CancellationTokenSource();
        old?.Cancel();
        old?.Dispose();
        long generation=session.Generation;
        try { await job(current.Token); }
        catch (Exception) when (current!=work || current.IsCancellationRequested || closing) { }
        catch
        {
            if (generation!=session.Generation) return;
            if (capture) Halt("Picture unavailable. Input stopped. Check the window.");
            else { Render(); Say("Unavailable here. Your pictures still work."); }
        }
        finally
        {
            if (work==current) { work=null; current.Dispose(); }
        }
    }

    private async Task ReadyForResult(CancellationToken token,long generation)
    {
        while (surface?.Active==true) await Task.Delay(30,token);
        token.ThrowIfCancellationRequested();
        if (closing || !session.Armed || session.Generation!=generation || !session.Foreground)
        {
            if (!closing && session.Armed) Halt("Window changed. Input is off.");
            throw new OperationCanceledException();
        }
    }

    private Button CancelButton() => Key("cancel","Cancel","close",CancelChoice);
    private void ChooseAction(Tile? first)
    {
        proposal=null;
        session.Cancel();
        var choices=profile.Actions.OrderByDescending(a=>a.Id==first?.Id).ToArray();
        var buttons=Stack();
        if (view!=null && marker is Pixel at) buttons.Children.Add(Detail(view,at));
        foreach (var a in choices.Skip(alternativePage*3).Take(3))
            buttons.Children.Add(Key("pick"+a.Id,a.Label,a.Icon,()=>Propose(a),a==first?Tone.Soft:Tone.Plain));
        if (choices.Length>3)
            buttons.Children.Add(Key("others","More","more",()=>
            {
                alternativePage=(alternativePage+1)%((choices.Length+2)/3);
                ChooseAction(first);
            }));
        if (view!=null)
        {
            buttons.Children.Add(Key("retarget","Change target","picture",()=>ShowScene(view)));
            if (HasCloud) buttons.Children.Add(Columns(2,Key("suggest","Ask Luna","help",()=>Ask(Analysis.Suggest)),
                Key("prompt","Read prompt","inspect",()=>Ask(Analysis.Discover))));
        }
        buttons.Children.Add(CancelButton());
        Panel(first==null ? "Choose one action." : "Suggested first. You choose.",buttons);
    }

    private void Propose(Tile a,string? evidence=null)
    {
        if (!session.Armed || !a.Verified || session.Holding) return;
        context=session.BeginRequest();
        if (!session.Preview(context,a.Id)) { CancelChoice(); return; }
        proposal=a;
        changeChoice=()=>ChooseAction(null);
        var review=Stack();
        if (view!=null && marker is Pixel location)
        {
            review.Children.Add(Detail(view,location));
            review.Children.Add(Text("Manual aim. Check where you’re pointing.",16,Muted));
        }
        review.Children.Add(Symbol(a.Icon,46));
        review.Children.Add(Text(a.Label,23,Ink,true));
        if (evidence!=null) review.Children.Add(Text(evidence,17,Muted));
        if (transcript.Length>0) review.Children.Add(Text("Heard  ·  "+transcript,17,Muted));
        review.Children.Add(Text(a.Binding.Mode=="tap" ? "Tap "+a.Binding.Code : $"Pulse {a.Binding.Code} for {a.Binding.DurationMs} ms"));
        review.Children.Add(Key("accept","Do it","check",ConfirmChoice,Tone.Primary));
        review.Children.Add(Columns(2,Key("change","Change","edit",()=>changeChoice?.Invoke()),CancelButton()));
        if (prefs.Voice && view==null && worked.Contains(a.Id) && a.Binding.Mode=="tap" && !a.Binding.Mouse)
            review.Children.Add(Key("voiceconfirm","Say confirm","mic",()=>Listen(true)));
        Panel("Check your choice.",review);
    }

    private void ConfirmChoice()
    {
        var a=proposal;
        if (a==null || !session.Armed) return;
        var request=context;
        proposal=null;
        if (view==null || marker==null) { Deliver(a,request,null); return; }
        var first=view;
        var pixel=marker.Value;
        Panel("Checking your target locally…",CancelButton());
        Run(async token=>
        {
            using var current=await services.Frames.CaptureAsync(session.Lease,token);
            await ReadyForResult(token,request.Generation);
            bool stable=await Task.Run(()=>services.Tracker.Unchanged(first,current,pixel,services.Clock.Milliseconds),token);
            await ReadyForResult(token,request.Generation);
            if (!stable || !current.Fresh(session.Lease,services.Clock.Milliseconds))
            {
                Halt("I can’t verify this view. Choose the target again.");
                return;
            }
            Deliver(a,request,current.Timestamp);
        },true);
    }

    private void Deliver(Tile a,Request request,long? stamp)
    {
        var result=session.Confirm(request,stamp);
        if (result is not (Delivery.Sent or Delivery.Holding)) { CancelChoice(); return; }
        ClearChoice();
        if (!worked.Contains(a.Id)) { testing=a; ShowTrial(a); return; }
        Panel("Sent. Did it work?",Key("yes","Worked","check",()=>{ Render(); Say("Ready for your next choice."); },Tone.Soft),
            Key("again","Try again","refresh",()=>{ if (stamp==null) Propose(a); else AskInspect(); }),
            Key("different","Change","edit",()=>ChooseAction(null)),CancelButton());
    }

    private void Listen(bool confirmation)
    {
        if (!prefs.Voice || speaking || !session.Armed) return;
        var proposed=proposal;
        if (confirmation && proposed==null) return;
        long id=speech.Listen(speaking);
        long generation=session.Generation;
        var phrases=profile.Actions.SelectMany(a=>a.Aliases.Prepend(a.Label)).Concat(["Stop","Cancel","Help"]);
        Panel(confirmation ? "Mic on · Say Confirm or Cancel" : "Mic on · Speak now",
            Key("finish","Finish","mic",services.Speech.Finish,Tone.Primary),CancelButton());
        Run(async token=>
        {
            var heard=await services.Speech.ListenAsync(confirmation ? ["Confirm","Stop","Cancel"] : phrases,confirmation,token);
            await ReadyForResult(token,generation);
            if (!speech.Accept(id,heard,speaking) || heard==null)
            {
                Render();
                Say("Mic off. Choose a picture or try again.");
                return;
            }
            var phrase=SafeJson.Phrase(heard.Text);
            if (phrase=="STOP") { Halt("Spoken Stop. Input is off."); return; }
            if (phrase=="CANCEL") { CancelChoice(); return; }
            if (confirmation)
            {
                if (phrase=="CONFIRM" && proposal==proposed && heard.Confidence>=.9f) ConfirmChoice();
                else CancelChoice();
                return;
            }
            if (phrase=="HELP") { Render(); Help(); return; }
            transcript=heard.Text;
            var match=Communication.Resolve(transcript,profile.Actions);
            if (match!=null) { Propose(match); return; }
            var panel=Stack(Text(transcript,20,Ink,true),Key("correct","Speak again","mic",()=>Listen(false)));
            if (HasCloud) panel.Children.Add(Key("interpret","Ask Luna","help",()=>Ask(Analysis.Suggest),Tone.Soft));
            panel.Children.Add(Key("pick","Choose pictures","controls",()=>{transcript="";ChooseAction(null);}));
            panel.Children.Add(CancelButton());
            Panel("Mic off. Is this what you meant?",panel);
        });
    }

    private void Narrate()
    {
        if (!prefs.Narrate || speaking) return;
        var summary=string.Join(". ",new[]{notes.Goal,notes.Hint}.Concat(profile.Actions.Skip(page*4).Take(4).Select(a=>a.Label)));
        Run(async token=>
        {
            speaking=true;
            try
            {
                Say("Reading aloud. Microphone off.");
                await services.Speech.ReadAsync(summary,token);
                await Task.Delay(500,token);
                Say("Read-aloud finished.");
            }
            finally { speaking=false; }
        });
    }
}
