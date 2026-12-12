namespace InputX.Core;

public sealed record ResumeCard(int Version, string Goal, string Completed, string Next, long SavedUtc, string ProfileId);

/// Session notes cannot represent a binding, target, permission, screenshot or action queue.
public sealed class GoalNotes
{
    public string Goal { get; private set; } = "";
    public string Picture { get; private set; } = "flag";
    public string Completed { get; private set; } = "";
    public string Next { get; private set; } = "";
    public string FirstHint { get; private set; } = "";
    public string MoreHint { get; private set; } = "";
    public bool InReview { get; private set; }
    public bool Remember { get; set; }
    private int level;
    private string[] Steps => new[] { Goal, FirstHint, MoreHint }.Where(t => t.Length > 0).ToArray();
    public string Hint => Steps.ElementAtOrDefault(level - 1) ?? "";
    public string More() { level = Math.Min(level + 1, Steps.Length); return Hint; }
    public void Less() => level = Math.Max(0, level - 1);
    public void Hide() => level = 0;
    public void Continue() => InReview = false;

    public void Pin(string goal, string picture, string first, string more)
    {
        SafeJson.Require(SafeJson.Text(goal,120) && SafeJson.Text(picture,32) &&
            SafeJson.Text(first,160,true) && SafeJson.Text(more,160,true), "Check the goal and hint lengths.");
        if (Goal != goal) { Completed = Next = ""; Remember = false; }
        Goal=goal;
        Picture=picture;
        FirstHint=first;
        MoreHint=more;
        Hide();
        InReview=false;
    }

    public void Plan(string note)
    {
        SafeJson.Require(SafeJson.Text(note,160,true),"Check your note.");
        Next=note;
    }

    public void Verify(bool completed)
    {
        if (!completed || Next.Length == 0 || Goal.Length == 0) return;
        Completed=Next;
        Next="";
    }

    public void Correct(string last, string next)
    {
        SafeJson.Require(SafeJson.Text(last,160,true) && SafeJson.Text(next,160,true), "Check your notes.");
        Completed=last;
        Next=next;
    }

    public ResumeCard? ForStorage(long utc, string profileId) => Remember && Goal.Length > 0 ?
        new(1,Goal,Completed,Next,utc,profileId) : null;

    public void Restore(ResumeCard card)
    {
        SafeJson.Require(card.Version == 1 && Profiles.ValidId(card.ProfileId,'p') &&
            SafeJson.Text(card.Goal,120) && SafeJson.Text(card.Completed,160,true) &&
            SafeJson.Text(card.Next,160,true) && card.SavedUtc > 0, "Check the saved card.");
        Pin(card.Goal,"flag","","");
        Correct(card.Completed,card.Next);
        Remember=InReview=true;
    }

    public void Forget()
    {
        Goal=Completed=Next=FirstHint=MoreHint="";
        Picture="flag";
        Remember=InReview=false;
        Hide();
    }
}
