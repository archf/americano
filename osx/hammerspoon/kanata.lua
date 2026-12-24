-- Hammerspoon supplies a dynamic host API, not the hs mocks in test files.
---@type any
local hs = hs

-- Kanata owns keyboard/side-button input; Hammerspoon supplies app context and Ctrl+click.
-- No shell commands or root-side app queries. Match `make -C kanata run`'s loopback port.
local M = {}
local PORT = 5829
local layers = {
  ["com.google.Chrome"] = "browser",
  ["org.mozilla.firefox"] = "browser",
  ["com.googlecode.iterm2"] = "terminal",
  ["com.apple.Terminal"] = "terminal",
  ["org.alacritty"] = "alacritty",
  ["com.tinyspeck.slackmacgap"] = "slack",
  ["com.apple.finder"] = "finder",
  ["ai.opencode.desktop"] = "opencode",
}
local overlays = {
  ["nav-left"] = true, ["nav-right"] = true,
}

function M.layerForApp(app)
  if not app then
    return "base"
  end
  -- Preserve Karabiner's exact nvim-qt executable exception.
  if app:path() == "/usr/local/bin/nvim-qt" then
    return "editor"
  end
  local bundle = app:bundleID() or ""
  if layers[bundle] then
    return layers[bundle]
  end
  if bundle:match("^com%.google%.Chrome") or bundle:match("^org%.mozilla%.firefox") then
    return "browser-tabs"
  end
  if bundle:match("^com%.apple%.finder") then
    return "finder"
  end
  return "base"
end

function M.start()
  local bridge = { ready = false }
  ---@type string?
  local sentLayer = nil
  local mousePress = false
  local logger = hs.logger.new("kanata", "warning")

  local function desiredLayer()
    return M.layerForApp(hs.application.frontmostApplication())
  end

  local function connected()
    local socket = bridge.socket
    return socket ~= nil and socket:connected()
  end

  local function send(message)
    if connected() then
      bridge.socket:write(hs.json.encode(message) .. "\n")
    end
  end

  local function syncLayer(force)
    local layer = desiredLayer()
    if bridge.ready and (force or sentLayer ~= layer) then
      send({ ChangeLayer = { new = layer } })
      sentLayer = layer
    end
  end

  local function connect()
    if bridge.socket then
      bridge.socket:disconnect()
    end
    bridge.ready = false
    sentLayer = nil
    local socket = hs.socket.new()
    bridge.socket = socket
    socket:setCallback(function(data)
      if bridge.socket ~= socket then
        return
      end
      local ok, message = pcall(hs.json.decode, data)
      if ok and type(message) == "table" then
        if message.LayerNames then
          local found = {}
          for _, name in ipairs(message.LayerNames.names) do
            found[name] = true
          end
          -- Do not enable the companion against the Linux config or another server.
          bridge.ready = found.base and found.browser and found["browser-tabs"] and found.terminal
              and found.alacritty and found.editor and found.slack and found.finder
              and found.opencode or false
          syncLayer(true)
        elseif message.CurrentLayerName then
          if not overlays[message.CurrentLayerName.name]
              and message.CurrentLayerName.name ~= desiredLayer() then
            syncLayer(true)
          end
        elseif message.ConfigFileReload then
          bridge.ready = false
          send({ RequestLayerNames = {} })
        elseif message.Error or message.status == "Error" then
          logger.w(hs.json.encode(message))
        end
      end
      socket:read("\n")
    end)
    socket:connect("127.0.0.1", PORT, function()
      if bridge.socket == socket then
        send({ RequestLayerNames = {} })
        socket:read("\n")
      end
    end)
  end

  bridge.watcher = hs.application.watcher.new(function(_, event)
    if event == hs.application.watcher.activated then
      syncLayer(false)
    end
  end):start()

  -- Reconnect after Kanata restarts. Also detect live reloads that reset base.
  bridge.timer = hs.timer.doEvery(1, function()
    if not connected() then
      connect()
    else
      syncLayer(false)
      send({ RequestCurrentLayerName = {} })
    end
  end)

  local types = hs.eventtap.event.types
  local leftControlMask = hs.eventtap.event.rawFlagMasks.deviceLeftControl
  bridge.mouseTap = hs.eventtap.new({
    types.leftMouseDown, types.leftMouseUp, types.rightMouseDown, types.otherMouseDown
  }, function(event)
    local isPress = event:getType() == types.leftMouseDown
        or event:getType() == types.rightMouseDown or event:getType() == types.otherMouseDown
    if isPress and bridge.ready and connected() then
      send({ ActOnFakeKey = { name = "mouse-chord", action = "Tap" } })
    end
    if event:getType() == types.leftMouseDown then
      mousePress = bridge.ready and connected()
          and desiredLayer() == "browser"
          and (event:rawFlags() & leftControlMask) ~= 0
    end
    if mousePress then
      local flags = event:getFlags()
      flags.ctrl = nil
      flags.cmd = true
      event:setFlags(flags)
    end
    if event:getType() == types.leftMouseUp then
      mousePress = false
    end
    return false
  end):start()

  function bridge.stop()
    bridge.ready = false
    bridge.watcher:stop()
    bridge.timer:stop()
    bridge.mouseTap:stop()
    if bridge.socket then
      bridge.socket:disconnect()
    end
  end

  connect()
  return bridge
end

return M
