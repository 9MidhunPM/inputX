-- Fake compositor. This harness cannot inject input.
local game = {pid=42, stable_id="1800001c", address="0xf00", title="Minecraft 26.4 - Singleplayer",
              class="com.mojang.minecraft", mapped=true, visible=true}
local w = game
local down = false
local held = {}
local events, binds, calls = {}, {}, {}
local function handle() return {remove=function() end, is_enabled=function() return true end} end
local tick,one,exclusive
hl = {
    bind=function(h,cb) binds[h]=cb return handle() end,
    on=function(name,cb) events[name]=cb return handle() end,
    get_active_window=function() return w end,
    get_layers=function() return exclusive and {exclusive} or {} end,
    get_window=function(sel) assert(sel == "address:0xf00") return game end,
    is_key_down=function(code) return down or held[code] or false end,
    dispatch=function(p) assert(p.window == game) table.insert(calls,p.key .. ":" .. p.state) end,
    dsp={send_key_state=function(p) return p end,send_shortcut=function(p) p.state="tap" return p end},
    timer=function(cb,opts) if opts.type=="repeat" then tick=cb else one=cb end return {set_enabled=function() end} end,
}
assert(dofile("ix/guard.lua")=="installed")
local s=__inputx
assert(not binds["SUPER + SHIFT + bracketleft"])
assert(s.select("another-window")=="wrong-window")
s.rpc(s.epoch,"voice-on",game.stable_id)
s.rpc(s.epoch,"pictures",game.stable_id)
s.rpc(s.epoch,"arm")
assert(s.phase=="idle" and not s.id)
local function key(code, state)
    -- Hyprland sends XKB code, time in ms, then state. The physical key
    -- state changes after the callback. Listeners must not consume input.
    assert(events["input.keyboard.key"](code, 31037951, state) == nil)
    if state == 1 then held[code] = true elseif state == 0 then held[code] = nil end
end
local function brackets_up()
    key(34,0)
    key(35,0)
end
local function expect(...)
    local expected = {...}
    assert(table.concat(calls,",") == table.concat(expected,","), table.concat(calls,","))
    calls = {}
end
local function start()
    w=game
    assert(s.select(game.stable_id)=="arming")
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
assert(s.select(game.stable_id)=="wrong-window")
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
    assert(s.select(game.stable_id)=="arming")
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
-- Push-to-talk also works in single-command mode. An empty clip can
-- finish without game input, or a held clip can be cancelled directly.
w,exclusive=game,nil
assert(s.select(game.stable_id)=="arming")
s.rpc(s.epoch,"arm")
key(34,1)
key(35,1)
assert(s.phase=="voice" and s.reason=="ptt-held")
s.rpc(s.epoch,"voice-off")
assert(s.phase=="armed" and not s.overlay)
brackets_up()
key(35,1)
key(34,1)
brackets_up()
assert(s.phase=="voice" and s.reason=="ptt-released")
exclusive={mapped=true,keyboard_interactivity=0,namespace="inputx-voice",pid=77}
s.rpc(s.epoch,"listen","",77)
s.rpc(s.epoch,"heard")
assert(s.phase=="running")
s.rpc(s.epoch,"finish")
assert(s.phase=="armed" and not s.overlay)
s.remove()
-- A picture menu can own keyboard focus only for this epoch and the verified UI process.
local picture_source = source:gsub("false %-%- INPUTX_PICTURES", "true -- INPUTX_PICTURES", 1)
assert(assert(load(picture_source))()=="installed")
s=__inputx
-- Picture-only launches cannot open a microphone.
w,exclusive=game,nil
assert(s.select(game.stable_id)=="arming")
s.rpc(s.epoch,"arm")
s.rpc(s.epoch,"voice-on")
assert(s.phase=="armed")
key(34,1)
key(35,1)
brackets_up()
assert(s.phase=="armed")
s.rpc(s.epoch,"stop")
local function pictures()
    w,exclusive=game,nil
    assert(s.select(game.stable_id)=="arming")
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
hands = hands:gsub("false %-%- INPUTX_PICTURES", "true -- INPUTX_PICTURES")
assert(assert(load(hands))()=="installed")
s=__inputx
w,exclusive=game,nil
assert(s.select(game.stable_id)=="arming")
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

-- The chord is an observer, not a global hotkey or a new keyboard grab.
assert(not binds["bracketleft"] and not binds["bracketright"])
local before_calls = #calls
local function arm_game()
    w,exclusive=game,nil
    assert(s.select(game.stable_id)=="arming")
    s.rpc(s.epoch,"arm")
    assert(s.phase=="armed")
end
local function show_mic()
    exclusive={mapped=true,keyboard_interactivity=0,namespace="inputx-voice",pid=77}
    s.rpc(s.epoch,"listen","",77)
    assert(s.phase=="voice" and s.overlay==77)
end
local function talk(a,b)
    local previous_epoch=s.epoch
    key(a,1)
    assert(s.epoch==previous_epoch)
    key(b,1)
    assert(s.epoch==previous_epoch+1 and s.phase=="voice" and s.reason=="ptt-held")
    tick()
    return s.epoch
end
w={pid=777,stable_id="outside"}
local idle_epoch=s.epoch
key(34,1)
key(35,1)
brackets_up()
assert(s.phase=="idle" and s.epoch==idle_epoch)
w=game
key(34,1)
arm_game()
key(35,1)
assert(s.phase=="armed") -- both presses must occur after arming
brackets_up()
for _,mod in ipairs({37,105,50,62,64,108,133,134}) do
    key(mod,1)
    key(34,1)
    key(35,1)
    key(mod,0)
    assert(s.phase=="armed")
    brackets_up()
    key(35,1)
    key(mod,1)
    key(34,1)
    key(mod,0)
    assert(s.phase=="armed")
    brackets_up()
end

local clip=talk(34,35)
key(34,1)
key(35,2)
show_mic()
s.rpc(clip,"heard")
s.rpc(clip,"down","space",120)
assert(s.phase=="voice" and s.reason=="ptt-held" and not s.key)
key(34,0)
assert(s.epoch==clip and s.phase=="voice" and s.reason=="ptt-released")
s.rpc(clip,"heard")
assert(s.phase=="running")
s.rpc(clip,"finish")
assert(s.phase=="armed" and not s.overlay)
-- Re-pressing a single bracket while the other stays down never retriggers.
key(34,1)
key(35,0)
key(35,1)
assert(s.phase=="armed" and s.epoch==clip)
brackets_up()
clip=talk(35,34)
key(34,0)
key(35,0)
assert(s.reason=="ptt-released" and s.epoch==clip)
s.rpc(clip,"heard")
assert(s.phase=="voice") -- release alone does not replace the mic interlock
show_mic()
s.rpc(clip,"heard")
s.rpc(clip,"next")
s.rpc(s.epoch,"again")
assert(s.phase=="armed" and not s.overlay)

-- Switching from hands-free invalidates the old listener, keeps the HUD
-- guarded and requires the new listener to register before it can submit.
s.rpc(s.epoch,"voice-on")
show_mic()
local old_listener=s.epoch
clip=talk(34,35)
s.rpc(old_listener,"cancel")
s.rpc(old_listener,"heard")
key(35,0)
assert(s.epoch==clip and s.phase=="voice" and s.reason=="ptt-released")
s.rpc(clip,"heard")
assert(s.phase=="voice")
show_mic()
s.rpc(clip,"heard")
assert(s.phase=="running")
s.rpc(clip,"finish")
assert(s.phase=="armed" and not s.overlay)
brackets_up()

-- Every safety exit invalidates the whole clip, even if a late release or
-- a delayed RPC arrives after the player has already rearmed.
clip=talk(35,34)
show_mic()
binds["CTRL + SHIFT + F10"]()
assert(s.phase=="idle" and s.reason=="stopped")
arm_game()
key(35,0)
key(35,1)
s.rpc(clip,"heard")
assert(s.phase=="armed")
brackets_up()
talk(34,35)
show_mic()
key(9,1)
key(9,0)
brackets_up()
assert(s.phase=="idle" and s.reason=="manual-input")
arm_game()
talk(34,35)
show_mic()
exclusive=nil
tick()
brackets_up()
assert(s.phase=="idle" and s.reason=="overlay-lost")
arm_game()
talk(34,35)
w=nil
brackets_up()
assert(s.phase=="idle" and s.reason=="focus-lost")
arm_game()
talk(35,34)
held[35]=nil
tick()
brackets_up()
assert(s.phase=="idle" and s.reason=="ptt-lost")
arm_game()
key(34,1)
game.title="Minecraft 26.4 - Multiplayer"
key(35,1)
brackets_up()
assert(s.phase=="idle" and s.reason=="focus-lost")
game.title="Minecraft 26.4 - Singleplayer"
assert(#calls==before_calls)

-- Idle focus is passive. Only an explicit request can start verification.
assert(not binds["SUPER + SHIFT + bracketleft"])
w,exclusive=game,nil
local function idle()
    assert(s.phase=="idle" and not s.id and not s.overlay and not s.key)
end
local function reset()
    binds["CTRL + SHIFT + F10"]()
    w,exclusive=game,nil
    brackets_up()
    idle()
end
local function pending(reason)
    assert(s.phase=="arming" and s.reason==reason and s.id==game.stable_id)
    local epoch=s.epoch
    for _,op in ipairs({"listen","heard","submit","bar","down","hold","use","picturebar","next"}) do
        s.rpc(epoch,op,"space",77)
    end
    assert(s.phase=="arming" and s.reason==reason and s.epoch==epoch)
    assert(not s.overlay and not s.bar and not s.key and #calls==before_calls)
    return epoch
end
local function verified(epoch,phase,reason)
    s.rpc(epoch,"arm")
    assert(s.phase==phase and s.reason==reason and s.epoch==epoch)
    assert(not s.key and not s.overlay and #calls==before_calls)
end
local standby=s.epoch
events["window.active"]()
tick()
s.rpc(s.epoch,"poll")
key(34,1)
key(34,0)
key(35,1)
key(35,0)
idle()
assert(s.epoch==standby)

-- Dock actions require the window ID seen when the button was drawn.
for _,op in ipairs({"pictures","voice-on"}) do
    for _,id in ipairs({"","other",1234,game.stable_id.." "}) do
        s.rpc(s.epoch,op,id)
        idle()
    end
    s.rpc(s.epoch,op)
    s.rpc(s.epoch-1,op,game.stable_id)
    idle()
end
s.rpc(s.epoch,"open",game.stable_id)
s.rpc(s.epoch,"voice-off",game.stable_id)
idle()
assert(s.epoch==standby)
local function request_while_blocked()
    for _,shortcut in ipairs({"SUPER + F9","SUPER + F8","SUPER + SHIFT + bracketright"}) do
        binds[shortcut]()
        idle()
    end
    s.rpc(s.epoch,"voice-on",game.stable_id)
    s.rpc(s.epoch,"pictures",game.stable_id)
    key(35,1)
    key(34,1)
    brackets_up()
    idle()
end
w=nil
request_while_blocked()
w=game
game.title="Minecraft 26.4 - Multiplayer"
request_while_blocked()
game.title="Minecraft 26.4 - Singleplayer"
exclusive={mapped=true,keyboard_interactivity=1,namespace="other-app"}
request_while_blocked()
exclusive=nil
local enabled_stop=s.emergency.is_enabled
s.emergency.is_enabled=function() return false end
request_while_blocked()
s.emergency.is_enabled=enabled_stop
assert(s.epoch==standby)

binds["SUPER + F9"]()
local typed=pending("typed")
verified(typed,"requested","selected")
s.rpc(typed,"bar")
assert(s.phase=="bar")
s.rpc(typed,"owner","",83)
exclusive={mapped=true,keyboard_interactivity=1,namespace="rofi",pid=83}
assert(s.rpc(typed,"poll"):match("|no|off|"))
s.rpc(typed,"submit")
assert(s.phase=="bar")
exclusive=nil
assert(s.rpc(typed,"poll"):match("|yes|off|"))
s.rpc(typed,"submit")
assert(s.phase=="running")
s.rpc(typed,"finish")
assert(s.phase=="armed")
reset()
for _,dock in ipairs({false,true}) do
    if dock then s.rpc(s.epoch,"pictures",game.stable_id)
    else binds["SUPER + F8"]() end
    local picture=pending("pictures")
    verified(picture,"requested","pictures")
    s.rpc(picture,"picturebar","",82)
    assert(s.phase=="bar" and s.bar==82)
    reset()
    if dock then s.rpc(s.epoch,"voice-on",game.stable_id)
    else binds["SUPER + SHIFT + bracketright"]() end
    local listen=pending("voice-start")
    verified(listen,"voice","selected")
    show_mic()
    s.rpc(listen,"voice-off")
    assert(s.phase=="armed" and not s.overlay)
    reset()
end

-- A press before a focus change is never half of a later chord, even
-- when the original game regains focus before the second bracket.
key(34,1)
w=nil
events["window.active"]()
w=game
events["window.active"]()
key(35,1)
idle()
brackets_up()
key(35,1)
exclusive={mapped=true,keyboard_interactivity=1,namespace="other-app"}
tick()
exclusive=nil
key(34,1)
idle()
brackets_up()
key(34,1)
w={pid=43,stable_id="other",address="0xbeef",title=game.title,class=game.class,mapped=true,visible=true}
key(35,1)
s.rpc(s.epoch,"voice-on",game.stable_id)
s.rpc(s.epoch,"pictures",game.stable_id)
idle()
brackets_up()
w=game
key(34,1)
binds["CTRL + SHIFT + F10"]()
key(35,1)
idle()
brackets_up()
key(50,1)
key(35,1)
key(34,1)
key(50,0)
brackets_up()
idle()

-- A held chord gets one voice epoch only after Python verifies the game.
key(34,1)
key(35,1)
clip=pending("ptt-held")
tick()
verified(clip,"voice","ptt-held")
show_mic()
s.rpc(clip,"heard")
assert(s.phase=="voice")
key(35,0)
assert(s.reason=="ptt-released" and s.epoch==clip)
s.rpc(clip,"heard")
assert(s.phase=="running")
s.rpc(clip,"finish")
assert(s.phase=="armed")
reset()

-- A quick tap during verification cannot turn into hands-free listening
-- or authorize input even if a delayed acknowledgement arrives.
key(35,1)
key(34,1)
clip=pending("ptt-held")
key(35,0)
key(35,1)
brackets_up()
assert(pending("ptt-released")==clip)
s.rpc(clip,"resume")
verified(clip,"voice","ptt-released")
show_mic()
s.rpc(clip,"heard")
for _,op in ipairs({"hold","down","use","leap","next","resume"}) do
    s.rpc(clip,op,"space",100)
end
assert(not s.key and s.epoch==clip and #calls==before_calls)
s.rpc(clip,"finish")
assert(s.phase=="armed" and not s.overlay)
reset()

-- Emergency stop, Escape, and focus loss all revoke pending requests.
key(34,1)
key(35,1)
clip=pending("ptt-held")
reset()
s.rpc(clip,"arm")
s.rpc(clip,"listen","",77)
s.rpc(clip,"heard")
s.rpc(clip,"voice-on",game.stable_id)
idle()
binds["SUPER + SHIFT + bracketright"]()
clip=pending("voice-start")
key(9,1)
key(9,0)
s.rpc(clip,"arm")
idle()
binds["SUPER + F9"]()
clip=pending("typed")
w=nil
events["window.active"]()
w=game
s.rpc(clip,"arm")
idle()
assert(#calls==before_calls)
-- First request from a pause, then another pause caused by our own bar.
-- Each verified menu may issue Escape once, never twice.
binds["SUPER + F9"]()
typed=pending("typed")
s.rpc(typed,"resume")
assert(s.phase=="arming" and calls[#calls]=="Escape:tap")
s.rpc(typed,"arm")
s.rpc(typed,"bar")
s.rpc(typed,"owner","",77)
s.rpc(typed,"submit")
s.rpc(typed,"resume")
assert(s.phase=="running" and #calls==before_calls+2 and calls[#calls]=="Escape:tap")
s.rpc(typed,"resume")
assert(s.phase=="idle" and s.reason=="resume-blocked" and #calls==before_calls+2)
s.remove()
print("Guard simulation passed")
