using System.Windows.Controls;
using InputX.Core;
using static InputX.App.Ui;

namespace InputX.App;

internal sealed partial class Shell
{
    private const string GoalTitle = "My goal", CardFile = "resume.json";
    private GoalNotes notes = new();

    private void RestoreNotes()
    {
        TryLocal(() =>
        {
            var recovered = store.Read(CardFile,bytes =>
            {
                var local = new GoalNotes();
                local.Restore(SafeJson.Read<ResumeCard>(bytes));
                return local;
            });
            if (recovered != null) notes=recovered;
            if (store.Warning != null) Tell(store.Warning);
        });
    }

    private void KeepNotes()
    {
        var summary = notes.ForStorage(DateTimeOffset.UtcNow.ToUnixTimeSeconds(),Map.ProfileId);
        if (summary != null) store.SaveData(CardFile,summary);
    }

    private void Goals()
    {
        back=null;
        if (notes.Goal.Length == 0) { GoalEditor(); return; }
        var hint = Text(notes.Hint,20,Ink);
        void UpdateHint() => hint.Text = notes.Hint;
        var help = Row(Btn("Explain goal",()=>{ notes.Hide(); notes.More(); UpdateHint(); },"info"),
            Btn("More help",()=>{ notes.More(); UpdateHint(); },"help",Tone.Soft),
            Btn("Less help",()=>{ notes.Less(); UpdateHint(); },"undo"),Btn("Hide hints",()=>{notes.Hide();UpdateHint();},"close"));
        var review = Row(Btn("Continue",()=>{notes.Continue(); ShowPage(ControlsTitle);},"go",Tone.Primary),
            Btn("Correct",GoalEditor,"edit"),Btn("Forget",ForgetCard,"close"));
        if (planner!=null && planner.Available)
        {
            help.Children.Add(Btn("Ask Luna",()=>CloudReview(new(Analysis.Explain,[],"One clue without the answer.",notes.Goal,[]),
                answer=>Explain(answer.Advice!),()=>{ CancelMedia(); Goals(); }),"help"));
            if (selected!=null) help.Children.Add(Btn("Hint from a picture",()=>StartCapture(Analysis.Explain),"picture"));
        }
        var step = Row();
        if (notes.Next.Length != 0)
            step.Children.Add(Btn("I finished this step",()=>TryLocal(()=>{ notes.Verify(true); KeepNotes(); Goals(); }),"check",Tone.Soft));
        step.Children.Add(Btn("Take a break",()=>TryLocal(()=>{ Stop("Controls off. The game may continue."); KeepNotes(); ShowPage("Practice"); }),"pause"));
        Page("Where was I?",notes.Remember ? "Resume card saved on this PC. Input is off." : "In memory until you close InputX.",
            Card(Stack(Row(Symbol(notes.Picture,34),Text(notes.Goal,23,Ink,true)),
                Text("Last confirmed  ·  " + (notes.Completed.Length == 0 ? "No step marked yet" : notes.Completed)),
                Text("Next choice  ·  " + (notes.Next.Length == 0 ? "You decide" : notes.Next)),step),Tint),
            review,help,hint);
    }

    private void GoalEditor()
    {
        back = notes.Goal.Length==0 ? () => ShowPage("Practice") : Goals;
        var goal = Field("Goal",notes.Goal,120);
        var first = Field("First hint",notes.FirstHint,160);
        var more = Field("More help",notes.MoreHint,160);
        var last = Field("Last step I completed",notes.Completed,160);
        var next = Field("One next choice",notes.Next,160);
        var save = Check("Save a resume card on this PC",notes.Remember);
        var icon = notes.Picture;
        var pictures = Row();
        var sample = Symbol(icon,36);
        foreach (var token in new[]{"flag","star","heart","picture","home","sun"})
        {
            var b = Btn("",()=>{icon=token; sample.Text=Glyph(token);},token);
            pictures.Children.Add(Named(b,"Choose "+token));
        }
        void Pin() => TryLocal(() =>
        {
            var wasSaved=notes.Remember;
            var oldNext=notes.Next;
            var changed=notes.Goal.Length!=0 && notes.Goal!=goal.Text.Trim();
            notes.Pin(goal.Text.Trim(),icon,first.Text.Trim(),more.Text.Trim());
            if (!changed) notes.Correct(last.Text.Trim(),next.Text.Trim());
            else notes.Plan(next.Text == oldNext ? "" : next.Text.Trim());
            notes.Remember=save.IsChecked==true;
            if (wasSaved && !notes.Remember) store.Forget(CardFile);
            KeepNotes();
            Goals();
            Tell("Goal pinned. Only you can mark progress.");
        });
        Page("Pin a goal","Add optional hints in your own words. They stay local.",
            Row(sample,pictures),Labeled("Goal",goal),
            Columns(2,Labeled("First hint",first),Labeled("More help",more)),
            Columns(2,Labeled("Last step I completed",last),Labeled("One next choice",next)),save,
            Text("Saves the goal, confirmed step, next choice, date and profile reference. No screenshot or input permission.",16, Muted),
            Row(Btn("Pin goal",Pin,"pin",Tone.Primary),Btn("Cancel",GoBack,"back")));
    }

    private void ForgetCard() => TryLocal(() =>
    {
        if (notes.Remember) store.Forget(CardFile);
        notes.Forget();
        ShowPage("Practice");
        Tell("Goal and resume card cleared.");
    });
}
