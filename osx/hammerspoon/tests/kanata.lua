-- Minimal hs mocks exercise routing and socket lifecycle without a GUI session.
local root = (debug.getinfo(1, "S").source:sub(2):match("^(.*)/") or ".") .. "/.."
local sockets, timers, watchers, taps = {}, {}, {}, {}
local frontmost = nil
local json = {}
local jsonIndex = 0

local function app(bundle, path)
  return {
    bundleID = function() return bundle end,
    path = function() return path or "/Applications/test.app" end,
  }
end

hs = {
  logger = { new = function() return { w = function() end } end },
  json = {
    encode = function(value)
      jsonIndex = jsonIndex + 1
      local key = "json" .. jsonIndex
      json[key] = value
      return key
    end,
    decode = function(value) return assert(json[value:gsub("\n$", "")]) end,
  },
  application = {
    frontmostApplication = function() return frontmost end,
    watcher = { activated = 1 },
  },
  socket = {},
  timer = {},
  eventtap = { event = {
    types = { leftMouseDown = 1, leftMouseUp = 2, rightMouseDown = 3, otherMouseDown = 4 },
    rawFlagMasks = { deviceLeftControl = 1, deviceRightControl = 2 },
  } },
}

local function lifecycle(callback)
  return {
    callback = callback,
    start = function(self) self.active = true; return self end,
    stop = function(self) self.active = false end,
  }
end

function hs.application.watcher.new(callback)
  local watcher = lifecycle(callback)
  table.insert(watchers, watcher)
  return watcher
end
function hs.timer.doEvery(_, callback)
  local timer = lifecycle(callback):start()
  table.insert(timers, timer)
  return timer
end
function hs.eventtap.new(_, callback)
  local tap = lifecycle(callback)
  table.insert(taps, tap)
  return tap
end
function hs.socket.new()
  local socket = { online = false, writes = {}, reads = 0 }
  function socket:setCallback(callback) self.callback = callback end
  function socket:connect(host, port, callback)
    assert(host == "127.0.0.1" and port == 5829)
    self.connectCallback = callback
    return self
  end
  function socket:establish() self.online = true; self.connectCallback() end
  function socket:connected() return self.online end
  function socket:disconnect() self.online = false end
  function socket:write(data) table.insert(self.writes, hs.json.decode(data)) end
  function socket:read(delimiter) assert(delimiter == "\n"); self.reads = self.reads + 1 end
  function socket:receive(message) self.callback(hs.json.encode(message) .. "\n") end
  table.insert(sockets, socket)
  return socket
end

local M = dofile(root .. "/kanata.lua")
assert(M.layerForApp(nil) == "base")
for bundle, layer in pairs({
  ["com.google.Chrome"] = "browser", ["org.mozilla.firefox"] = "browser",
  ["org.alacritty"] = "alacritty", ["com.apple.Terminal"] = "terminal",
  ["com.googlecode.iterm2"] = "terminal", ["com.apple.finder"] = "finder",
  ["com.tinyspeck.slackmacgap"] = "slack", ["ai.opencode.desktop"] = "opencode",
  ["unknown"] = "base",
}) do
  assert(M.layerForApp(app(bundle)) == layer)
end
assert(M.layerForApp(app(nil, "/usr/local/bin/nvim-qt")) == "editor")
assert(M.layerForApp(app("com.google.Chrome.app.webapp")) == "browser-tabs")
assert(M.layerForApp(app("org.mozilla.firefox.beta")) == "browser-tabs")
assert(M.layerForApp(app("com.apple.finder.helper")) == "finder")

frontmost = app("com.google.Chrome")
local bridge = M.start()
local socket = sockets[#sockets]
assert(not bridge.ready)
socket:establish()
assert(socket.writes[1].RequestLayerNames)
local names = {
  "base", "browser", "browser-tabs", "terminal", "alacritty", "editor", "slack", "finder", "opencode",
}
socket:receive({ LayerNames = { names = names } })
assert(bridge.ready)
assert(socket.writes[#socket.writes].ChangeLayer.new == "browser")

local function mouse(kind, rawFlags)
  local event = { flags = { ctrl = true, shift = true } }
  function event:getType() return kind end
  function event:rawFlags() return rawFlags end
  function event:getFlags() return self.flags end
  function event:setFlags(flags) self.flags = flags end
  assert(bridge.mouseTap.callback(event) == false)
  return event.flags
end
local flags = mouse(1, 1)
assert(flags.cmd and flags.shift and not flags.ctrl)
assert(socket.writes[#socket.writes].ActOnFakeKey.name == "mouse-chord")
frontmost = app("com.apple.Terminal")
-- A click release is latched even after focus/physical modifier changes.
flags = mouse(2, 0)
assert(flags.cmd and not flags.ctrl)
bridge.watcher.callback(nil, hs.application.watcher.activated)
assert(socket.writes[#socket.writes].ChangeLayer.new == "terminal")
assert(mouse(1, 1).ctrl)
mouse(2, 0)
frontmost = app("com.google.Chrome")
assert(mouse(1, 2).ctrl) -- Right Ctrl is not the enabled Karabiner mouse rule.
mouse(2, 0)

-- Other mouse presses only cancel modifier-alone taps; Kanata owns side buttons.
assert(mouse(4, 1).ctrl)
assert(socket.writes[#socket.writes].ActOnFakeKey.name == "mouse-chord")

socket:receive({ ConfigFileReload = { new = "macos.kbd" } })
assert(not bridge.ready)
assert(socket.writes[#socket.writes].RequestLayerNames)
socket:receive({ LayerNames = { names = names } })
assert(socket.writes[#socket.writes].ChangeLayer.new == "browser")
socket:receive({ CurrentLayerName = { name = "base" } })
assert(socket.writes[#socket.writes].ChangeLayer.new == "browser")
for _, overlay in ipairs({ "nav-left", "nav-right" }) do
  local before = #socket.writes
  socket:receive({ CurrentLayerName = { name = overlay } })
  assert(#socket.writes == before) -- Heartbeat must not reset held NAV.
end
frontmost = app("org.alacritty")
bridge.watcher.callback(nil, hs.application.watcher.activated)
assert(socket.writes[#socket.writes].ChangeLayer.new == "alacritty")
local before = #socket.writes
socket:receive({ CurrentLayerName = { name = "nav-right" } })
assert(#socket.writes == before)
socket:disconnect()
assert(mouse(1, 1).ctrl)
bridge.timer.callback()
local replacement = sockets[#sockets]
assert(replacement ~= socket and not bridge.ready)
replacement:establish()
replacement:receive({ LayerNames = { names = { "base" } } })
assert(not bridge.ready and mouse(1, 1).ctrl)
replacement:receive({ LayerNames = { names = names } })
assert(bridge.ready)
bridge.stop()
assert(not bridge.ready and not bridge.timer.active and not bridge.watcher.active)
assert(not bridge.mouseTap.active and not replacement:connected())
print("Hammerspoon Kanata bridge tests passed")
