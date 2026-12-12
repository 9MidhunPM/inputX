using InputX.Core;

namespace InputX.Core.Tests;

public class MemoryTests
{
    [Fact]
    public void OnlyAPlayerCanRecordProgressAndPersistenceRequiresConsent()
    {
        var notes = new GoalNotes();
        notes.Pin("Reach a landmark","flag","Look nearby","Check signs");
        notes.Plan("Wait");
        Assert.Null(notes.ForStorage(100,"p_test"));
        Assert.Equal("",notes.Completed);
        notes.Verify(false);
        Assert.Equal("",notes.Completed);
        notes.Plan("Inspect");
        notes.Verify(true);
        notes.Plan("Try again");
        Assert.Equal("Inspect",notes.Completed);
        notes.Remember=true;
        var card = notes.ForStorage(123,"p_test")!;
        var next = new GoalNotes();
        next.Restore(SafeJson.Read<ResumeCard>(SafeJson.Write(card)));
        Assert.True(next.InReview);
        Assert.Equal("Inspect",next.Completed);
        Assert.Equal("Try again",next.Next);
        Assert.Empty(next.Hint);
        next.Forget();
        Assert.Null(next.ForStorage(125,"p_test"));
        Assert.Empty(next.Goal);
        Assert.Empty(next.Completed);
        Assert.Empty(next.Next);
        Assert.False(next.Remember);
    }

    [Fact]
    public void HelpIsReversibleAndNeverChangesGoalOrProgress()
    {
        var notes = new GoalNotes();
        notes.Pin("Find the object","sun","Look","Compare");
        Assert.Equal("Find the object",notes.More());
        Assert.Equal("Look",notes.More());
        Assert.Equal("Compare",notes.More());
        notes.Less();
        Assert.Equal("Look",notes.Hint);
        notes.Hide();
        Assert.Empty(notes.Hint);
        Assert.Equal("Find the object",notes.Goal);
        Assert.Empty(notes.Completed);
        notes.Pin("Other","heart","","");
        Assert.Empty(notes.Hint);
        Assert.Equal("Other",notes.More());
    }

    [Fact]
    public void RefuseInvalidSummary()
    {
        var notes = new GoalNotes();
        Assert.Throws<InvalidDataException>(() => notes.Restore(new(2,"Remember","","",100,"p_test")));
        Assert.Throws<InvalidDataException>(() => notes.Restore(new(1,"Remember","\u202e","",100,"p_test")));
    }
}
