-- Fake compositor. This harness cannot inject input.
local game = {pid=42, stable_id="1800001c", address="0xf00", title="Minecraft 26.4 - Singleplayer",
              class="com.mojang.minecraft", mapped=true, visible=true}
local w = game
local down = false
local events, binds, calls = {}, {}, {}
local function handle() return {remove=function() end, is_enabled=function() return true end} end
local tick,one,exclusive
hl = {
    bind=function(h,cb) binds[h]=cb return handle() end,
    on=function(name,cb) events[name]=cb return handle() end,
    get_active_window=function() return w end,
    get_layers=function() return exclusive and {exclusive} or {} end,
    get_window=function(sel) assert(sel == "address:0xf00") return game end,
    is_key_down=function(_) return down end,
    dispatch=function(p) assert(p.window == game) table.insert(calls,p.key .. ":" .. p.state) end,
    dsp={send_key_state=function(p) return p end,send_shortcut=function(p) p.state="tap" return p end},
    timer=function(cb,opts) if opts.type=="repeat" then tick=cb else one=cb end return {set_enabled=function() end} end,
}
assert(dofile("ix/guard.lua")=="installed")
local s=__inputx
local function expect(...)
    local expected = {...}
    assert(table.concat(calls,",") == table.concat(expected,","), table.concat(calls,","))
    calls = {}
end
local function start()
    w=game
    binds["SUPER + SHIFT + bracketleft"]()
    assert(s.phase=="arming")
    s.rpc(s.epoch,"arm")
    binds["SUPER + F9"]()
    s.rpc(s.epoch,"bar")
    w=nil
    tick()
    assert(s.phase=="bar")
    w=game
    s.rpc(s.epoch,"submit")
    assert(s.phase=="running")
end
game.title="Minecraft 26.4 - Multiplayer"
binds["SUPER + SHIFT + bracketleft"]()
assert(s.phase=="idle")
game.title="Minecraft 26.4 - Singleplayer"
start()
s.rpc(s.epoch,"down","space",110)
local old=s.epoch
binds["CTRL + SHIFT + F10"]()
assert(s.phase=="idle")
expect("code:65:down","code:9:down","code:9:up","code:65:up")
start()
s.rpc(old,"down","w",100)
expect()
s.rpc(s.epoch,"down","w",120)
w={pid=72,stable_id="2"}
events["window.active"]()
assert(s.phase=="idle")
expect("code:25:down","code:25:up")
start()
s.rpc(s.epoch,"down","s",100)
for _=1,6 do tick() end
assert(s.phase=="idle")
expect("code:39:down","code:9:down","code:9:up","code:39:up")
start()
down=true
s.rpc(s.epoch,"down","w",120)
assert(s.phase=="idle")
expect()
down=false
start()
s.rpc(s.epoch,"hold","w",210)
s.rpc(s.epoch,"leap","space")
assert(s.jump=="space" and s.key=="w")
binds["CTRL + SHIFT + F10"]()
assert(s.phase=="idle" and not s.jump and not s.key)
expect("code:25:down","code:65:down","code:9:down","code:9:up","code:65:up","code:25:up")
start()
s.rpc(s.epoch,"hold","w",220)
s.rpc(s.epoch,"leap","space")
for _=1,4 do tick() end
assert(not s.jump and s.key=="w")
s.rpc(s.epoch,"up")
local first_step = s.epoch
s.rpc(first_step,"next")
s.rpc(first_step,"down","space",110)
assert(s.epoch==first_step+1 and s.phase=="running" and not s.key)
expect("code:25:down","code:65:down","code:65:up","code:25:up")
binds["CTRL + SHIFT + F10"]()
start()
s.rpc(s.epoch,"down","w",400)
events["config.unload"]()
assert(s.phase=="idle")
expect("code:25:down","code:25:up")
start()
s.rpc(s.epoch,"hold","w",500)
s.rpc(s.epoch,"renew","w",500)
binds["CTRL + SHIFT + F10"]()
assert(s.phase=="idle")
expect("code:25:down","code:9:down","code:9:up","code:25:up")
start()
s.rpc(s.epoch,"hold","s",350)
events["input.keyboard.key"](9,0,1)
assert(s.phase=="idle")
expect("code:39:down","code:39:up")
start()
s.rpc(s.epoch,"down","space",110)
exclusive={mapped=true,keyboard_interactivity=1,namespace="someone-else"}
tick()
assert(s.phase=="idle")
expect("code:65:down","code:65:up")
exclusive=nil
start()
s.rpc(s.epoch,"use")
s.rpc(s.epoch,"use")
assert(s.phase=="idle")
expect("mouse:273:tap")
start()
s.rpc(s.epoch,"resume")
s.rpc(s.epoch,"resume")
assert(s.phase=="idle")
expect("Escape:tap")
start()
for _=1,202 do tick() end
assert(__inputx==nil)
-- Test the opt-in voice shortcut and the compositor side of the mic interlock.
local source = assert(io.open("ix/guard.lua")):read("a")
local enabled = source:gsub("false %-%- INPUTX_VOICE", "true -- INPUTX_VOICE")
assert(assert(load(enabled))()=="installed")
s=__inputx
assert(not binds["SUPER + SHIFT + P"])
assert(s.phase=="idle" and not s.live)
game.title="Minecraft 26.4 - Singleplayer"
local function voice()
    w=game
    exclusive=nil
    binds["SUPER + SHIFT + bracketleft"]()
    s.rpc(s.epoch,"arm")
    binds["SUPER + SHIFT + bracketright"]()
    assert(s.phase=="voice")
end
voice()
s.rpc(s.epoch,"listen","",77)
assert(s.phase=="idle" and s.reason=="overlay-lost")
voice()
exclusive={mapped=true,keyboard_interactivity=0,namespace="inputx-voice",pid=76}
s.rpc(s.epoch,"listen","",77)
assert(s.phase=="idle" and s.reason=="overlay-lost")
voice()
exclusive={mapped=true,keyboard_interactivity=0,namespace="inputx-voice",pid=77}
s.rpc(s.epoch,"listen","",77)
local previous=s.epoch
s.rpc(s.epoch,"down","space",120)
assert(s.phase=="voice" and s.key==nil)
binds["CTRL + SHIFT + F10"]()
s.rpc(previous,"heard")
assert(s.phase=="idle" and s.key==nil)
voice()
exclusive={mapped=true,keyboard_interactivity=0,namespace="inputx-voice",pid=77}
s.rpc(s.epoch,"listen","",77)
exclusive=nil
tick()
assert(s.phase=="idle" and s.reason=="overlay-lost")
voice()
exclusive={mapped=true,keyboard_interactivity=0,namespace="inputx-voice",pid=77}
s.rpc(s.epoch,"listen","",77)
s.rpc(s.epoch,"heard")
assert(s.phase=="running")
s.rpc(s.epoch,"finish")
assert(s.phase=="armed")
binds["SUPER + SHIFT + bracketright"]()
binds["SUPER + SHIFT + bracketright"]()
assert(s.phase=="idle")
voice()
exclusive={mapped=true,keyboard_interactivity=0,namespace="inputx-voice",pid=77}
s.rpc(s.epoch,"listen","",77)
s.rpc(s.epoch,"heard")
s.rpc(s.epoch,"hold","w",230)
local prior=s.epoch
binds["CTRL + SHIFT + F10"]()
assert(s.phase=="idle" and not s.live and not s.key and calls[#calls]=="code:25:up")
s.rpc(prior,"down","space",120)
assert(s.phase=="idle" and not s.key)
voice()
s.rpc(s.epoch,"local")
assert(not s.live)
exclusive={mapped=true,keyboard_interactivity=0,namespace="inputx-voice",pid=77}
s.rpc(s.epoch,"listen","",77)
s.rpc(s.epoch,"heard")
s.rpc(s.epoch,"hold","w",240)
exclusive=nil
tick()
assert(s.phase=="idle" and s.reason=="overlay-lost" and not s.key and calls[#calls]=="code:25:up")
s.remove()
-- A picture menu can own keyboard focus only for this epoch and the verified UI process.
local picture_source = source:gsub("false %-%- INPUTX_PICTURES", "true -- INPUTX_PICTURES", 1)
assert(assert(load(picture_source))()=="installed")
s=__inputx
-- Picture-only launches cannot open a microphone.
w,exclusive=game,nil
binds["SUPER + SHIFT + bracketleft"]()
s.rpc(s.epoch,"arm")
s.rpc(s.epoch,"voice-on")
assert(s.phase=="armed")
s.rpc(s.epoch,"stop")
local function pictures()
    w,exclusive=game,nil
    binds["SUPER + SHIFT + bracketleft"]()
    s.rpc(s.epoch,"arm")
    binds["SUPER + F8"]()
    assert(s.phase=="requested" and s.reason=="pictures")
    s.rpc(s.epoch,"picturebar","",82)
    exclusive={mapped=true,keyboard_interactivity=1,namespace="inputx-pictures",pid=82}
    w=nil
    tick()
    assert(s.phase=="bar")
end
pictures()
w=game
s.rpc(s.epoch,"submit")
assert(s.phase=="bar")
exclusive=nil
s.rpc(s.epoch,"submit")
assert(s.phase=="running")
binds["CTRL + SHIFT + F10"]()
pictures()
exclusive.pid=90
tick()
assert(s.phase=="idle" and s.reason=="focus-lost")
pictures()
local abandoned=s.epoch
binds["CTRL + SHIFT + F10"]()
s.rpc(abandoned,"submit")
assert(s.phase=="idle" and not s.key)
s.remove()
local hands = enabled:gsub("false %-%- INPUTX_HANDS_FREE", "true -- INPUTX_HANDS_FREE")
assert(assert(load(hands))()=="installed")
s=__inputx
w,exclusive=game,nil
binds["SUPER + SHIFT + bracketleft"]()
s.rpc(s.epoch,"arm")
local armed = s.epoch
s.rpc(armed,"voice-on")
assert(s.phase=="voice" and s.epoch==armed+1)
s.rpc(s.epoch,"voice-on")
assert(s.phase=="voice" and s.epoch==armed+1)
exclusive={mapped=true,keyboard_interactivity=0,namespace="inputx-voice",pid=77}
s.rpc(s.epoch,"listen","",77)
s.rpc(s.epoch,"voice-off")
assert(s.phase=="armed" and not s.overlay)
s.rpc(s.epoch,"voice-off")
s.rpc(armed,"voice-on")
assert(s.phase=="armed")
binds["CTRL + SHIFT + F10"]()
s.rpc(s.epoch,"voice-on")
assert(s.phase=="idle")
s.remove()
print("Guard simulation passed")
