-- Minimal hs mocks exercise dictation routing without a GUI session.
local root = (debug.getinfo(1, "S").source:sub(2):match("^(.*)/") or ".") .. "/.."
local types = {
  keyDown = 10, keyUp = 11, flagsChanged = 12,
  leftMouseDown = 1, rightMouseDown = 3, otherMouseDown = 25,
}
local keycodes = { f15 = 113, alt = 58, rightalt = 61, shift = 56, cmd = 55, a = 0, d = 2 }
local clock = 0
local frontmost, url, tap = nil, nil, nil
local posted = {}

local function app(bundle)
  return { bundleID = function() return bundle end }
end

local function flagTable(list)
  local flags = {}
  for _, name in ipairs(list or {}) do flags[name] = true end
  function flags:containExactly(expected)
    local count = 0
    for name, value in pairs(self) do
      if value == true then count = count + 1 end
      assert(type(name) == "string")
    end
    for _, name in ipairs(expected) do
      if not self[name] then return false end
    end
    return count == #expected
  end
  return flags
end

hs = {
  eventtap = {
    event = {
      types = types,
      properties = { keyboardEventAutorepeat = 8 },
      newKeyEvent = function(_, key, isDown)
        local event = { key = key, isDown = isDown }
        function event:setFlags(flags) self.flags = flags end
        function event:post(target) self.app = target; table.insert(posted, self) end
        return event
      end,
    },
    new = function(eventTypes, callback)
      tap = { types = eventTypes, callback = callback }
      function tap:start() return self end
      return tap
    end,
  },
  keycodes = { map = {} },
  timer = {
    doAfter = function(_, callback) callback() end,
    absoluteTime = function() return clock end,
  },
  osascript = { applescript = function() return url ~= nil, url or "" end },
  application = { frontmostApplication = function() return frontmost end },
  window = { frontmostWindow = function() return { title = function() return "" end } end },
  axuielement = { applicationElement = function() return nil end },
}
for name, code in pairs(keycodes) do
  hs.keycodes.map[name] = code
  hs.keycodes.map[code] = name
end

dofile(root .. "/dictation-router.lua")
assert(tap, "router did not create an event tap")

local function send(kind, keyCode, flags, isRepeat)
  local event = {}
  function event:getType() return kind end
  function event:getKeyCode() return keyCode end
  function event:getFlags() return flagTable(flags) end
  function event:getProperty() return isRepeat and 1 or 0 end
  return tap.callback(event)
end

local function at(ms) clock = ms * 1e6 end

local function optionTap(keyCode, holdMs)
  at(0)
  assert(send(types.flagsChanged, keyCode, { "alt" }) == false)
  at(holdMs or 100)
  assert(send(types.flagsChanged, keyCode, {}) == false)
end

-- Returns the strokes posted since the last call as "flags+key" labels.
local function strokes()
  local result = {}
  for _, event in ipairs(posted) do
    if event.isDown then
      local mods = {}
      for _, name in ipairs({ "cmd", "ctrl", "alt", "shift" }) do
        if event.flags[name] then mods[#mods + 1] = name end
      end
      mods[#mods + 1] = event.key
      result[#result + 1] = table.concat(mods, "+")
    end
  end
  posted = {}
  return table.concat(result, " ")
end

local chrome = app("com.google.Chrome")
frontmost, url = chrome, "https://chatgpt.com/c/1"

-- Option taps route and are never consumed.
optionTap(keycodes.alt)
assert(strokes() == "ctrl+shift+d")
optionTap(keycodes.rightalt)
assert(strokes() == "ctrl+shift+d")
url = "https://gemini.google.com/app"
optionTap(keycodes.alt)
assert(strokes() == "cmd+shift+d")

-- Unrouted contexts send nothing.
url = "https://example.com"
optionTap(keycodes.alt)
assert(strokes() == "")
frontmost = app("org.alacritty")
optionTap(keycodes.rightalt)
assert(strokes() == "")
frontmost, url = chrome, "https://chatgpt.com/"

-- A hold, however long the chord takes, never fires.
optionTap(keycodes.alt, 251)
assert(strokes() == "")
optionTap(keycodes.alt, 2000)
assert(strokes() == "")

-- Option + key, even inside the tap window, is a chord.
at(0)
send(types.flagsChanged, keycodes.alt, { "alt" })
assert(send(types.keyDown, keycodes.a, { "alt" }) == false)
send(types.keyUp, keycodes.a, { "alt" })
at(100)
send(types.flagsChanged, keycodes.alt, {})
assert(strokes() == "")

-- Option + click is a chord.
at(0)
send(types.flagsChanged, keycodes.alt, { "alt" })
assert(send(types.leftMouseDown, nil, { "alt" }) == false)
at(100)
send(types.flagsChanged, keycodes.alt, {})
assert(strokes() == "")

-- Option + another modifier, in either order, is a chord.
at(0)
send(types.flagsChanged, keycodes.alt, { "alt" })
send(types.flagsChanged, keycodes.shift, { "alt", "shift" })
send(types.flagsChanged, keycodes.shift, { "alt" })
at(100)
send(types.flagsChanged, keycodes.alt, {})
assert(strokes() == "")
at(0)
send(types.flagsChanged, keycodes.cmd, { "cmd" })
send(types.flagsChanged, keycodes.alt, { "alt", "cmd" })
send(types.flagsChanged, keycodes.alt, { "cmd" })
send(types.flagsChanged, keycodes.cmd, {})
assert(strokes() == "")

-- Both Options together are a chord, and leave no stale tap behind.
at(0)
send(types.flagsChanged, keycodes.alt, { "alt" })
send(types.flagsChanged, keycodes.rightalt, { "alt" })
send(types.flagsChanged, keycodes.rightalt, { "alt" })
send(types.flagsChanged, keycodes.alt, {})
assert(strokes() == "")
optionTap(keycodes.alt)
assert(strokes() == "ctrl+shift+d")

-- The held F15 trigger is unchanged: consumed on routed sites, latched
-- through repeats, released by its own key up.
assert(send(types.keyDown, keycodes.f15, { "fn" }) == true)
assert(strokes() == "ctrl+shift+d")
assert(send(types.keyDown, keycodes.f15, { "fn" }, true) == true)
assert(send(types.keyUp, keycodes.f15, { "fn" }) == true)
assert(strokes() == "") -- toggle mode sends nothing on release
assert(send(types.keyUp, keycodes.f15, {}) == false)
assert(send(types.keyDown, keycodes.f15, { "cmd", "fn" }) == false)
url = "https://example.com"
assert(send(types.keyDown, keycodes.f15, { "fn" }) == false)
assert(send(types.keyUp, keycodes.f15, { "fn" }) == false)
assert(strokes() == "")

print("Hammerspoon dictation router tests passed")
