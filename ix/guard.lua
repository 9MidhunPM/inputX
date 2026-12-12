-- Loaded into the active Hyprland Lua session via hyprctl repl, never on disk in ~/.config.
-- Stop and key-up run inside the compositor even if Python is blocked or has died.
local owner = "INPUTX_SESSION_TOKEN"
local voice_enabled = false -- INPUTX_VOICE
local pictures_enabled = false -- INPUTX_PICTURES
local hands_free = false -- INPUTX_HANDS_FREE
if __inputx then return "busy" end
local s = {owner=owner, epoch=0, phase="idle", reason="ready", handles={}, life=0, ticks=0}
s.live = false
__inputx = s

local function match(w)
    return w and w.class == "com.mojang.minecraft" and w.mapped and not w.hidden
        and w.visible and w.title:match("^Minecraft%*? [^\n]+ %- Singleplayer$")
end

local function same(w)
    return w and w.stable_id == s.id and w.pid == s.pid and w.address == s.address
end

local function valid()
    local w = hl.get_active_window()
    return same(w) and match(w)
end

-- Minecraft's controls refer to physical keys. Pin the US XKB code for both
-- halves of a press, even if a different keyboard or modifier is active at stop.
local codes = {space=65, Escape=9, Left=113, Right=114, Up=111, Down=116,
               Shift_L=50, Shift_R=62, Control_L=37, Control_R=105, Alt_L=64, Alt_R=108}
for start,row in pairs({[10]="1234567890",[24]="qwertyuiop",[38]="asdfghjkl",[52]="zxcvbnm"}) do
    for i=1,#row do codes[row:sub(i,i)] = start+i-1 end
end

local function send(w, key, state)
    local code = assert(codes[key], "unsupported control")
    local result = hl.dispatch(hl.dsp.send_key_state({window=w, mods="", key="code:" .. code, state=state}))
    if result == false then error("dispatch failed") end
end

local function escape(w)
    local ok, result = pcall(function()
        return hl.dispatch(hl.dsp.send_shortcut({window=w, mods="", key="Escape"}))
    end)
    if not ok or result == false then s.fault = true end
end

-- One short jump may overlap forward. The compositor owns both releases.
local function release_jump()
    local key = s.jump
    if not key then return true end
    s.jump = nil
    local ok = pcall(function()
        local w = hl.get_window("address:" .. s.address)
        if same(w) then send(w, key, "up") end
    end)
    if not ok then s.fault = true end
    return ok
end

local function release(interrupted)
    local jump_ok = release_jump()
    if not s.key then return true end
    local k = s.key
    s.key, s.moving = nil, nil
    local address, id, pid, epoch = s.address, s.id, s.pid, s.epoch
    local ok = pcall(function()
        local w = hl.get_window("address:" .. address)
        if not same(w) then return end
        send(w, k, "up")
        if interrupted then
            -- Deliver a redundant up after the stop chord's modifier updates.
            -- Never re-press, release another player's physical key or refocus.
            s.retry = hl.timer(function()
                if s.epoch ~= epoch or s.key or hl.is_key_down(k) then return end
                local current = hl.get_active_window()
                if current and current.pid == pid and current.stable_id == id and current.address == address then
                    if not pcall(send, current, k, "up") then s.fault = true end
                end
            end, {type="oneshot", timeout=35})
        end
    end)
    if not ok then s.fault = true end
    return ok and jump_ok
end

local function stop(reason)
    -- Hyprland dispatchers reuse the last input timestamp. A virtual keyboard
    -- can leave it at zero. On a later hardware shortcut SDL may enqueue hours
    -- of catch-up repeats *before* delivering the release, dropping key-up.
    -- An Escape press with the current timestamp replaces SDL's repeating key.
    -- Limit this to a held key in the same focused game. Jump can repeat too.
    local pause = s.key and s.phase == "running" and valid()
        and (reason == "stopped" or reason == "disarmed" or reason == "heartbeat-lost"
             or reason == "key-timeout" or reason == "exit")
    s.epoch = s.epoch + 1
    s.phase = "idle"
    s.first_bracket, s.ptt, s.listen_epoch = nil, nil, nil
    if pause and valid() and not hl.is_key_down("Escape") then
        -- Use explicit states inside a bind. send_shortcut can inherit the
        -- triggering chord's down/up state instead of sending both halves.
        local w = hl.get_active_window()
        local pressed = pcall(send, w, "Escape", "down")
        local released = pcall(send, w, "Escape", "up")
        if not pressed or not released then s.fault = true end
    end
    release(true)
    s.reason = s.fault and "release-failed" or reason
    s.id, s.pid, s.address, s.bar, s.overlay = nil, nil, nil, nil, nil
end

function s.remove()
    stop("exit")
    if s.timer then s.timer:set_enabled(false) end
    for _,handle in ipairs(s.handles) do pcall(function() handle:remove() end) end
    if __inputx == s then __inputx = nil end
    return "removed"
end

local function arm()
    if s.phase ~= "idle" then stop("disarmed") return end
    local w = hl.get_active_window()
    if s.fault or not match(w) then stop("not-singleplayer") return end
    s.id, s.pid, s.address = w.stable_id, w.pid, w.address
    s.epoch, s.phase, s.reason = s.epoch + 1, "arming", "selected"
end

local function open(pictures)
    if (s.phase == "armed" or (hands_free and s.phase == "voice")) and valid() then
        s.overlay, s.ptt = nil, nil
        s.epoch, s.phase, s.reason = s.epoch + 1, "requested", pictures == true and "pictures" or "selected"
    elseif s.phase == "idle" then
        stop("arm-first")
    end
end

local function voice()
    if s.phase == "armed" and valid() then
        s.epoch, s.phase, s.reason = s.epoch + 1, "voice", "selected"
    elseif (hands_free or s.ptt) and s.phase == "voice" and valid() then
        s.epoch, s.phase, s.reason = s.epoch + 1, "armed", "mic-off"
        s.overlay, s.ptt = nil, nil
    elseif s.phase == "idle" then
        stop("arm-first")
    else
        stop("stopped")
    end
end

-- Explicit one-command session for a user-selected, already focused stable ID.
function s.select(id)
    local w = hl.get_active_window()
    if s.phase ~= "idle" or not match(w) or w.stable_id ~= id then return "wrong-window" end
    arm()
    return s.phase
end

local function check()
    if s.phase == "idle" then return end
    if not s.emergency:is_enabled() then stop("stop-disabled") return end
    local shown = false
    s.picture_shown = false
    for _,l in ipairs(hl.get_layers()) do
        if l.mapped and l.namespace == "inputx-voice" and l.pid == s.overlay
            and l.keyboard_interactivity == 0 then shown = true end
        if l.mapped and l.keyboard_interactivity == 1 then
            if s.phase == "bar" and s.reason == "pictures" and l.namespace == "inputx-pictures"
                    and l.pid == s.bar then
                s.picture_shown = true
            elseif not (s.phase == "bar" and s.reason ~= "pictures" and l.namespace == "rofi"
                        and (not s.bar or l.pid == s.bar)) then
                stop("focus-lost")
                return
            end
        end
    end
    if s.overlay and not shown then stop("overlay-lost") return end
    local w = hl.get_active_window()
    if not w and s.phase == "bar" then return end
    if not same(w) or not match(w) then stop("focus-lost") end
end

-- Passive observation keeps the individual bracket keys available for typing.
-- Hyprland reports XKB codes and is_key_down reflects the state *before*
-- this event. Only a fresh first press in the same armed epoch can pair.
local left, right = 34, 35
local modifiers = {37, 105, 50, 62, 64, 108, 133, 134} -- Ctrl, Shift, Alt, Super
local function bracket(code, state)
    if state == 0 then
        s.first_bracket = nil
        if s.ptt and s.phase == "voice" and s.reason == "ptt-held" then
            check()
            if s.ptt then s.reason = "ptt-released" end
        end
        return
    end
    if state ~= 1 or hl.is_key_down(code) then return end
    local first = s.first_bracket
    s.first_bracket = nil
    if s.phase ~= "armed" and not (hands_free and s.phase == "voice" and not s.ptt) then return end
    for _,mod in ipairs(modifiers) do
        if hl.is_key_down(mod) then return end
    end
    check()
    if s.phase == "idle" or not valid() then return end
    local other = code == left and right or left
    if not hl.is_key_down(other) then
        s.first_bracket = {code=code, epoch=s.epoch}
    elseif first and first.code == other and first.epoch == s.epoch then
        -- The previous listener must lose its authority immediately, but
        -- keep watching its overlay until the new listener registers.
        s.epoch, s.phase, s.reason = s.epoch + 1, "voice", "ptt-held"
        s.ptt = true
    end
end

local function bind(combo, name, action)
    local b = hl.bind(combo, action, {description="InputX " .. name, dont_inhibit=true, submap_universal=true})
    table.insert(s.handles, b)
    return b
end

local function watch(event, action)
    table.insert(s.handles, hl.on(event, action))
end

local function tick()
    s.life = s.life + 1
    if s.life > 200 then s.remove() return end
    if s.life > 60 and s.phase ~= "idle" then stop("heartbeat-lost") end
    if s.ptt and s.reason == "ptt-held" and
        (not hl.is_key_down(left) or not hl.is_key_down(right)) then
        -- A disappearing keyboard is not permission to submit a clip.
        stop("ptt-lost")
    end
    if s.jump then
        s.jump_ticks = s.jump_ticks - 1
        if s.jump_ticks <= 0 and not release_jump() then stop("release-failed") return end
    end
    if s.key and s.ticks <= 0 then
        stop("key-timeout")
    end
    if s.key then s.ticks = s.ticks - 1 end
    if s.phase ~= "idle" then check() end
end

function s.rpc(epoch, op, arg, ms)
    s.life = 0
    check()
    if op == "shutdown" then return s.remove() end
    if op == "stop" and (epoch == -1 or epoch == s.epoch) then stop("stopped") end
    if op == "local" and epoch == s.epoch then s.live = false end
    if epoch == s.epoch and s.phase ~= "idle" then
        if op == "cancel" then stop("cancelled")
        elseif op == "resume" and (s.phase == "arming" or s.phase == "running") and valid() then
            if s.resumed == s.epoch or s.key or hl.is_key_down("Escape") then
                stop("resume-blocked")
            else
                s.resumed = s.epoch
                escape(hl.get_active_window())
                if s.fault then stop("resume-failed") end
            end
        elseif op == "arm" and s.phase == "arming" then s.phase = "armed"
        elseif op == "open" and s.phase == "armed" then open()
        elseif op == "pictures" and pictures_enabled then open(true)
        -- Explicit directions keep a delayed Mute tap from starting a new mic session.
        elseif op == "voice-on" and voice_enabled and s.phase == "armed" and valid() then voice()
        elseif op == "voice-off" and voice_enabled and s.phase == "voice" and valid() then voice()
        elseif op == "picturebar" and s.phase == "requested" and s.reason == "pictures" and ms > 0 then
            s.phase, s.bar = "bar", ms
        elseif op == "bar" and s.phase == "requested" and s.reason ~= "pictures" then s.phase = "bar"
        elseif op == "owner" and s.phase == "bar" then s.bar = ms
        elseif op == "submit" and s.phase == "bar" and valid() and not s.picture_shown then
            s.phase, s.bar = "running", nil
        elseif op == "listen" and s.phase == "voice" and valid() and ms > 0 then
            s.overlay, s.listen_epoch = ms, s.epoch
            check()
        elseif op == "heard" and s.phase == "voice" and s.overlay and valid()
            and (not s.ptt or (s.reason == "ptt-released" and s.listen_epoch == s.epoch)) then
            s.phase = "running"
        elseif op == "again" and hands_free and not s.ptt and s.phase == "running" and s.overlay and valid() then
            if s.key or s.fault then stop("release-failed")
            else s.epoch, s.phase, s.reason = s.epoch + 1, "voice", "listening" end
        elseif op == "next" and s.phase == "running" and valid() then
            if s.key or s.jump or s.fault then stop("release-failed")
            else s.epoch, s.reason = s.epoch + 1, "next" end
        elseif (op == "finish" or (s.ptt and op == "again")) and s.phase == "running" then
            release()
            s.overlay = nil
            if s.ptt then s.ptt, s.reason = nil, "mic-off" end
            if s.fault then stop("release-failed") else s.phase = "armed" end
        elseif (op == "down" or op == "hold") and s.phase == "running" and valid() then
            if s.key or ms < 20 or ms > 700 or hl.is_key_down(arg) then
                stop("key-busy")
            else
                s.key, s.ticks, s.moving, s.jumped = arg, math.ceil(ms / 25), op == "hold", false
                local ok = pcall(send, hl.get_active_window(), arg, "down")
                if not ok then stop("send-failed") end
            end
        elseif op == "leap" and s.phase == "running" and valid() then
            if not s.moving or not s.key or s.jumped or not codes[arg] or arg == s.key
                or arg == "Escape" or hl.is_key_down(arg) then
                stop("jump-blocked")
            else
                s.jump, s.jump_ticks, s.jumped = arg, 4, true
                if not pcall(send, hl.get_active_window(), arg, "down") then stop("send-failed") end
            end
        elseif op == "renew" and s.phase == "running" and valid() then
            if s.key ~= arg or not s.moving or ms < 20 or ms > 700 then
                stop("key-timeout")
            else
                s.ticks = math.ceil(ms / 25)
            end
        elseif op == "use" and s.phase == "running" and valid() and not s.key then
            if s.used == s.epoch then stop("duplicate-use")
            else
                s.used = s.epoch
                local ok, result = pcall(function()
                    return hl.dispatch(hl.dsp.send_shortcut({
                        window=hl.get_active_window(), mods="", key="mouse:273"}))
                end)
                if not ok or result == false then stop("use-failed") end
            end
        elseif op == "up" then
            if not release() then stop("release-failed") end
        end
    end
    local active = hl.get_active_window()
    return table.concat({"IX", s.epoch, s.phase, s.id or "-", s.pid or 0, s.reason,
        s.key or "-", valid() and "yes" or "no", s.live and "on" or "off",
        match(active) and active.stable_id or "-"}, "|")
end

local ok, err = pcall(function()
    s.emergency = bind("CTRL + SHIFT + F10", "stop", function() stop("stopped") end)
    bind("SUPER + SHIFT + bracketleft", "arm", arm)
    bind("SUPER + F9", "bar", open)
    if voice_enabled then
        bind("SUPER + SHIFT + bracketright", "voice", voice)
    end
    if pictures_enabled then
        bind("SUPER + F8", "pictures", function() open(true) end)
    end
    watch("window.active", check)
    -- Hand control back on a manual keystroke (including Escape, chat or
    -- inventory). Leave the modifiers, F10 and bracket keys to their binds.
    watch("input.keyboard.key", function(code, _, state)
        if voice_enabled and (code == left or code == right) then
            bracket(code, state)
            return
        end
        -- Allow ordinary play between utterances. During execution any
        -- manual game control still interrupts the controller.
        if hands_free and not s.ptt and s.phase == "voice" and (code == 25 or code == 38 or code == 39 or
            code == 40 or code == 65 or code == 33 or code == 75) then return end
        if (s.phase == "running" or s.phase == "voice") and state == 1
            and code ~= 76 and code ~= 37 and code ~= 105 and code ~= 50 and code ~= 62
            and code ~= 68 and code ~= 133 and code ~= 134 and not (pictures_enabled and code == 74)
            and code ~= 34 and not (voice_enabled and code == 35) then stop("manual-input") end
    end)
    watch("window.close", function(w) if same(w) then stop("closed") end end)
    watch("config.unload", function() stop("reload") end)
    s.timer = hl.timer(function()
        if not pcall(tick) then stop("guard-error") end
    end, {type="repeat", timeout=25})
end)
if not ok then s.remove() return "InputX: " .. tostring(err) end
return "installed"
