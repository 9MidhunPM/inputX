-- Synthetic Hyprland callbacks. No compositor connection or input device.
local file = assert(io.open("ix/guard.lua","r"))
local source = file:read("*a")
file:close()
for _,name in ipairs({"PHONE","PICTURES","VOICE","HANDS_FREE"}) do
    local count
    source, count = source:gsub("false %-%- INPUTX_"..name,"true -- INPUTX_"..name)
    assert(count==1)
end
local game = {
    pid=42, stable_id="abc", address="0x1234", title="Minecraft 26.4 - Singleplayer",
    class="com.mojang.minecraft", mapped=true, visible=true
}
local w, binds, events, calls, down, tick, cursor, layer
local function handle(entries,key)
    return {remove=function() entries[key]=nil end,is_enabled=function() return true end}
end
hl={
    bind=function(combo,action,opts)
        if combo:match("^mouse") then assert(opts.non_consuming) end
        binds[combo]=action
        return handle(binds,combo)
    end,
    on=function(name,action) events[name]=action return handle(events,name) end,
    timer=function(action,opts)
        if opts.type=="repeat" then tick=action end
        return {set_enabled=function() end}
    end,
    is_key_down=function(code) return down[code] or false end,
    get_active_window=function() return w end,
    get_window=function() return game end,
    get_cursor_pos=function() return {x=cursor,y=1} end,
    get_layers=function() return layer and {layer} or {} end,
    dispatch=function(p)
        assert(p.window==game)
        table.insert(calls,p.key..":"..(p.state or "tap"))
    end,
    dsp={send_key_state=function(p) return p end,send_shortcut=function(p) return p end},
}
local function start()
    if __inputx then __inputx.remove() end
    w, binds, events, calls, down, cursor, layer = game, {}, {}, {}, {}, 0, nil
    assert(assert(load(source))()=="installed")
    return __inputx
end
local function arm()
    down[133],down[50]=true,true
    binds["SUPER + SHIFT + bracketleft"]()
    down[133],down[50]=nil,nil
end
local function pair(s)
    s.rpc(s.epoch,"phone-ready")
    assert(s.reason=="phone-paired" and s.phase=="idle" and not s.id)
end
local function begin(s)
    pair(s)
    arm()
    assert(s.phase=="arming" and s.reason=="phone")
    s.rpc(s.epoch,"arm")
    assert(s.phase=="armed" and s.id==game.stable_id and s.pid==game.pid)
end
local function walk(s)
    begin(s)
    s.rpc(s.epoch,"phone-run","abc",42)
    assert(s.phase=="running" and s.reason=="phone")
    s.rpc(s.epoch,"hold","w",165)
    s.rpc(s.epoch,"leap","space",0)
    assert(s.key and s.jump)
end

local s=start()
arm()
assert(s.phase=="idle")
assert(s.select("abc")=="wrong-window")
binds["SUPER + F9"]()
binds["SUPER + F8"]()
binds["SUPER + SHIFT + bracketright"]()
events["input.keyboard.key"](34,0,1)
down[34]=true
events["input.keyboard.key"](35,0,1)
down[34]=nil
assert(s.phase=="idle" and not s.id and #calls==0)
s.rpc(3,"phone-ready")
arm()
assert(s.phase=="idle")
pair(s)
w=nil
arm()
assert(s.phase=="idle")
w=game
down[25]=true
arm()
assert(s.phase=="idle")
down[25]=nil
layer={mapped=true, keyboard_interactivity=1, namespace="other"}
arm()
assert(s.phase=="idle")
layer=nil
arm()
s.rpc(s.epoch,"phone-run","abc",42)
assert(s.phase=="arming")
s.rpc(s.epoch,"arm")
for _,args in ipairs({{s.epoch-1,"abc",42},{s.epoch,"def",42},{s.epoch,"abc",43}}) do
    s.rpc(args[1],"phone-run",args[2],args[3])
    assert(s.phase=="armed")
end
for _,op in ipairs({"voice-on","voice-off","open","pictures","submit","heard","hold","resume"}) do
    s.rpc(s.epoch,op,"w",100)
    assert(s.phase=="armed" and not s.key and not s.overlay)
end
for i=1,2 do
    s.rpc(s.epoch,"phone-run","abc",42)
    assert(s.phase=="running")
    assert(s.rpc(s.epoch,"phone-run","abc",42):match("|phone%-denied|"))
    assert(s.phase=="running" and s.reason=="phone")
    for _,op in ipairs({"down","use","again","next","resume","listen","voice-on","pictures"}) do
        s.rpc(s.epoch,op,"w",100)
        assert(s.phase=="running" and not s.key and not s.overlay and #calls==0)
    end
    s.rpc(s.epoch,"finish")
    assert(s.phase=="armed" and s.reason=="phone")
end
arm()
assert(s.phase=="idle" and not s.id)
s.rpc(s.epoch,"phone-ready")
arm()
assert(s.phase=="idle")
s.rpc(-1,"phone-close")
assert(not binds["SUPER + SHIFT + bracketleft"] and not binds["mouse:272"] and not events["screenshare.state"])
assert(binds["CTRL + SHIFT + F10"] and binds["SUPER + SHIFT + bracketright"] and binds["SUPER + F8"])
binds["SUPER + F9"]()
assert(s.phase=="arming" and s.reason=="typed")

for _,code in ipairs({37,50,25,26,28}) do
    s=start()
    begin(s)
    events["input.keyboard.key"](code,0,1)
    assert(s.phase=="idle" and s.reason=="manual-input")
end

for _,interrupt in ipairs({
    function() binds["CTRL + SHIFT + F10"]() end,
    function() s.rpc(-1,"phone-close") end,
    function() events["input.keyboard.key"](25,0,1) end,
    function() events["input.keyboard.key"](9,0,1) end,
    function() events["input.keyboard.key"](50,0,1) end,
    function() events["input.keyboard.key"](37,0,1) end,
    function() binds["mouse:272"]() end,
    function() binds["mouse_up"]() end,
    function() cursor=cursor+1 tick() end,
    function() w=nil events["window.active"]() end,
    function() w={pid=71,stable_id="abc",address=game.address} tick() end,
    function() w={pid=42,stable_id="abc",address="different"} tick() end,
    function() layer={mapped=true,keyboard_interactivity=1} tick() end,
    function() events["window.close"](game) end,
    function() for i=1,65 do tick() end end,
}) do
    s=start()
    walk(s)
    local epoch=s.epoch
    interrupt()
    assert(s.phase=="idle" and not s.key and not s.jump and not s.id)
    local released=table.concat(calls,",")
    assert(released:match("code:65:up") and released:match("code:25:up"))
    s.rpc(epoch,"phone-run","abc",42)
    s.rpc(epoch,"hold","w",100)
    if binds["SUPER + SHIFT + bracketleft"] then arm() end
    assert(s.phase=="idle" and not s.key)
end
s=start()
events["screenshare.state"]()
assert(s.phase=="idle" and s.reason=="screen-share")
s.rpc(s.epoch,"phone-ready")
arm()
assert(s.phase=="idle")
s.remove()
print("Phone guard simulation passed")
