using System.Collections.Immutable;
using System.Windows;
using System.Windows.Controls;
using InputX.Core;
using static InputX.App.Ui;

namespace InputX.App;

internal sealed partial class Shell
{
    private void Diff(Discovery page,Payload reviewed)
    {
        back=ControlsPage;
        var choices=Stack();
        var changes=Board.Changes(Map,page);
        var selectedRows=new List<(Difference Row,CheckBox Tick,TextBox Label,ComboBox Key)>();
        void Accept()
        {
            var checkedRows=selectedRows.Where(c=>c.Tick.IsChecked==true).ToList();
            if (checkedRows.Count==0) { Tell("Choose the buttons you checked."); return; }
            TryLocal(() =>
            {
                var revised=Map.Actions.ToBuilder();
                var ids=new HashSet<string>();
                foreach (var (diff,_,label,key) in checkedRows)
                {
                    SafeJson.Require(key.SelectedItem is string,"Choose a supported binding for each checked row.");
                    var old=diff.Existing;
                    var code=(string)key.SelectedItem;
                    var slot=old?.Slot ?? "custom";
                    var a=new Tile(old?.Id ?? Profiles.NewId(),slot,label.Text.Trim(),old?.Icon ?? slot,old?.Aliases ?? [],
                        new(code,"tap",0),"reviewed_capture",false);
                    SafeJson.Require(ids.Add(a.Id),"Choose only one version of a control.");
                    if (old!=null) revised[revised.IndexOf(old)]=a;
                    else revised.Add(a);
                }
                teaching.ApplyReviewedRows(revised.ToImmutable(),ids,recorder,()=>++gesture);
                foreach (var id in ids) worked.Remove(id);
                CancelMedia();
                if (teaching.Reviewed) PreviewBoard(Board.Build(Map,null,prefs.Order));
                else ControlsPage();
                Tell($"Rehearsed {ids.Count} approved bindings locally. No real input.");
            });
        }
        foreach (var d in changes)
        {
            var label=Field("Label",d.Row.Label,36);
            var key=Pick("Binding",Profiles.Codes,Profiles.Codes.IndexOf(d.Row.Candidate??""));
            var old=d.Existing==null ? "" : d.Existing.Binding.Code+" → ";
            var tick=Check("Use this button");
            choices.Children.Add(Card(Stack(Text($"{d.Status}   ·   {d.Row.Label}   {old}{d.Row.BindingText}",20,Ink,true),
                Text("Visible evidence  ·  "+d.Row.Evidence,16,Muted),Columns(2,label,key),tick)));
            selectedRows.Add((d,tick,label,key));
        }
        Page("Check the changes",string.IsNullOrWhiteSpace(page.PageNote)?"Skip a row by leaving it unchecked.":page.PageNote,
            Still.Preview(reviewed,240),choices,
            Row(Btn("Approve and rehearse",Accept,"check",Tone.Primary),Btn("Discard",ControlsPage,"back")));
    }

    private void Arrange()
    {
        if (planner==null || !planner.Available) { PreviewBoard(Board.Build(Map,null,prefs.Order)); return; }
        CloudReview(new(Analysis.Arrange,Map.Actions,"","",[]),
            result=>TryLocal(()=>PreviewBoard(Board.Build(Map,result.Board,prefs.Order))),ControlsPage);
    }

    private void PreviewBoard(Profile draft)
    {
        CancelMedia();
        back=ControlsPage;
        var stack=new Stack<Profile>();
        var tiles=Columns(2);
        void Paint()
        {
            tiles.Children.Clear();
            foreach (var a in draft.Actions)
            {
                void Change(int delta)
                {
                    stack.Push(draft);
                    int at=Math.Clamp(draft.Actions.IndexOf(a)+delta,0,draft.Actions.Length-1);
                    draft=draft with { Actions=draft.Actions.Remove(a).Insert(at,a) };
                    Paint();
                }
                var picture=Pick("Picture for "+a.Label,Icons.Keys.ToList(),Math.Max(0,Icons.Keys.ToList().IndexOf(a.Icon)));
                picture.SelectionChanged+=(_,_) =>
                {
                    if (picture.SelectedItem is not string icon) return;
                    stack.Push(draft);
                    draft=draft with {Actions=draft.Actions.Replace(a,a with {Icon=icon})};
                    Paint();
                };
                tiles.Children.Add(Card(Stack(Btn($"{a.Label}  ·  {a.Binding.Code}",()=>
                {
                    if (recorder.Record(++gesture,a)) Tell($"Preview only  ·  {BindingText(a)}");
                },a.Icon,Tone.Soft,true), picture,
                    Columns(2,Btn("Earlier",()=>Change(-1)),Btn("Later",()=>Change(1))))));
            }
        }
        void Commit() => TryLocal(()=>
        {
            teaching.ApplyBoard(draft);
            ControlsPage();
            Tell("Panel ready. Input is off.");
        });
        Paint();
        Page("Your picture panel","Tap a picture to practise. The first four appear on the rail.",
            Row(Btn("Use panel",Commit,"check",Tone.Primary),Btn("Undo",()=>{ if (stack.TryPop(out var previous)) {draft=previous;Paint();} },"undo"),
                Btn("Discard",ControlsPage,"back")),tiles);
        if (planner!=null && planner.Available)
            body.Children.Insert(2,Btn("Suggest pictures with Luna",Arrange,"controls"));
    }
}
