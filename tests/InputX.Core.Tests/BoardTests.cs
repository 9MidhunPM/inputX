using InputX.Core;
using System.Collections.Immutable;

namespace InputX.Core.Tests;

public sealed class BoardTests
{
    [Fact]
    public void ReviewedRowsCommitTogetherOnlyAfterRecording()
    {
        var t=new Teaching(Original);
        var old=t.Map;
        var proposed=old.Actions.Select(a=>a with {Source="reviewed_capture"}).ToImmutableArray();
        var sink=new RecordingSink();
        Assert.Throws<InvalidDataException>(()=>t.ApplyReviewedRows(proposed,[A.Id,B.Id],sink,()=>1));
        Assert.Same(old,t.Map);
        long id=2;
        t.ApplyReviewedRows(proposed,[A.Id,B.Id],sink,()=>++id);
        Assert.True(t.Reviewed);
        Assert.Equal(old.Revision+1,t.Map.Revision);
        Assert.Throws<InvalidDataException>(()=>t.ApplyReviewedRows(proposed,[A.Id],sink,()=>++id));
    }
    private static readonly Tile A = new("a_aaaa","up","North","star",[],new("C","tap",0),"manual",true);
    private static readonly Tile B = new("a_bbbb","custom","Drift","custom",[],new("B","tap",0),"manual",true);
    private static Profile Original => Profiles.Empty("Local") with { Actions=[A,B] };

    [Fact]
    public void DiffFlagsConflictsDuplicatesUnchangedAndUnknown()
    {
        RowDraft Row(string label,string code) => new(label,code,"visible label","visible");
        var changes = Board.Changes(Original,new([Row("North","C"),Row("Drift","Q"),Row("East","G"),
            Row("South","G"),Row("Side","C"),Row("Custom","Alt+F"),Row("Under","M"),Row("Under","M")],""));
        Assert.Equal([Change.Same,Change.Changed,Change.Conflict,Change.Conflict,Change.Conflict,Change.Unclear,Change.Duplicate,Change.Duplicate],
            changes.Select(c=>c.Status));
        Assert.Equal(A.Id,changes[0].Existing?.Id);
        Assert.Equal("Q",changes[1].Row.Candidate);
    }

    [Fact]
    public void PinnedRoleWinsAndPictureChoicesAreLocal()
    {
        var draft=Board.Build(Original,new([new(B.Id,"left"),new(A.Id,"custom")]),["up"]);
        Assert.Equal("star",draft.Actions[0].Icon);
        Assert.Equal(A.Id,draft.Actions[0].Id);
        Assert.Equal("left",draft.Actions[1].Icon);
        Assert.Equal(B.Binding,draft.Actions[1].Binding);
        Assert.True(draft.Revision>Original.Revision);
    }

    [Fact]
    public void ABoardCannotChangeAKeyOrCommitOnAnotherRevision()
    {
        var p=Original;
        var draft=Board.Build(p,null,[]);
        Assert.False(Board.CanApply(p with {Revision=23},draft));
        Assert.False(Board.CanApply(p,draft with {Actions=[A,B with {Binding=new("X","tap",0)}]}));
        Assert.True(Board.CanApply(p,draft));
        Assert.Throws<InvalidDataException>(()=>Board.Build(p,new([new(A.Id,"up"),new(A.Id,"left")]),[]));
    }

    [Fact]
    public void RenamingTheWindowCannotDetermineTheKey()
    {
        var random=new Random(522);
        for (int i=0;i<100;i++)
        {
            string key=Profiles.Codes.Where(c=>c!="B").OrderBy(_=>random.Next()).First();
            var p=Original with { Name=Guid.NewGuid().ToString(), Actions=[A with {Binding=new(key,"tap",0)},B] };
            Assert.Equal(key,Board.Build(p,null,[]).Actions[0].Binding.Code);
        }
    }
}
