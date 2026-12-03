---
-- Context-aware dictation router
--
-- Two kinds of trigger, configured in TRIGGERS:
--
--   held: a key Kanata | Karabiner generates (F15)
--     trigger DOWN ... held ... trigger UP
--
--   tap: a modifier (Option) pressed and released alone within
--        TAP_MAX_SECONDS; a key, click, other modifier or longer hold
--        in between cancels it. Tap events are never consumed.
--
-- Hammerspoon observes that event:
--
--   ChatGPT
--     -> consume a held trigger
--     -> emit Ctrl+Shift+D according to the route's mode
--
--   Gemini
--     -> consume a held trigger
--     -> emit Cmd+Shift+D according to the route's mode
--
--   everything else
--     -> do NOT consume anything
--     -> original trigger reaches OpenWhisper | Hex untouched
--
-- A tap emits one stroke, whatever the route's mode: tap to start, tap
-- again to stop.
--
-- Both routes apply in Google Chrome and Firefox. The ChatGPT shortcut has
-- to be configured in ChatGPT settings once per browser profile; Gemini's
-- shortcut is the same in both.
--
-- The triggers and the emitted shortcuts are configured in TRIGGERS and
-- ROUTES below.
--

---@diagnostic disable: undefined-global

local CHROME = "com.google.Chrome"
local FIREFOX = "org.mozilla.firefox"

local BROWSER_NAMES = {
  [CHROME] = "Chrome",
  [FIREFOX] = "Firefox",
}

----------------------------------------------------------------------
-- Configuration
----------------------------------------------------------------------

-- Input triggers.
--
-- Held triggers (key + mods): a shortcut produced by the keyboard remapper.
-- Modifiers match exactly: use {} for no modifiers or { "cmd" } for Cmd
-- only. macOS adds an Fn flag to function keys; it is ignored unless
-- listed. Supported modifiers: cmd, ctrl, alt, shift, fn.
-- Karabiner maps physical Left Ctrl to F15 with a simple modification,
-- then wraps F15 with a held Cmd in a complex modification. Caps Lock's
-- Left Ctrl output never matches that F15-only wrapper.
-- Kanata maps physical Left Ctrl and F15 directly to held Cmd+F15 instead.
--
-- Tap triggers (key + tap = true): a modifier key name from hs.keycodes.map
-- (alt, rightalt, ctrl, ...) pressed with no other modifier held.
local TRIGGERS = {
  { key = "f15", mods = {} }, -- F15, the OpenWhisper hotkey
  -- { key = "f15", mods = { "cmd" } }, -- Cmd+F15, held until physical Left Ctrl is released
  { key = "alt", tap = true },      -- left Option
  { key = "rightalt", tap = true }, -- right Option
}

-- Longest press that still counts as a tap. Kept below Hex's 300 ms hold
-- threshold so an Option tap never also starts a Hex recording.
local TAP_MAX_SECONDS = 0.25

local DEBUG = false -- Enable one decision log per input press, not repeats.

-- Dictation shortcut emitted per routed target.
--
--   domains: active tab URL matches one of these domains
--   titles:  window title contains one of these strings, used only when the
--            URL is unavailable or has no parseable domain
--   key:     key to emit, with the modifiers in `flags`
--   mode:    "hold" sends a stroke on press and release, for shortcuts
--            that toggle recording; "toggle" sends a stroke only on press;
--            "keyhold" holds the emitted key until the input is released,
--            for shortcuts that natively support hold-to-record
--
-- OpenWhisper always receives the original held input unchanged. Its
-- hold/toggle preference is configured in OpenWhisper, not these routes.
local ROUTES = {
  {
    -- Configured in ChatGPT keyboard settings. Cmd+Shift+D would conflict
    -- with the browser's "bookmark all tabs" shortcut.
    target = "ChatGPT",
    mode = "toggle",
    domains = { "chatgpt.com", "chat.openai.com" },
    titles = { "chatgpt" },
    key = "d",
    flags = { ctrl = true, shift = true },
  },
  {
    target = "Gemini",
    mode = "toggle",
    domains = { "gemini.google.com" },
    titles = { "google gemini" },
    key = "d",
    flags = { cmd = true, shift = true },
  },
}

for _, route in ipairs(ROUTES) do
  assert(route.mode == "hold" or route.mode == "toggle" or route.mode == "keyhold",
    "dictation-router: unknown mode for " .. route.target .. ": " .. tostring(route.mode))
end

local activePress = nil
local pendingTap = nil

local function log(message)
  if DEBUG then
    print("[dictation] " .. message)
  end
end

----------------------------------------------------------------------
-- URL helpers
----------------------------------------------------------------------

local function normalizeURL(value)
  if value == nil then
    return nil
  end

  local stringValue = tostring(value)
  return stringValue:match("(https?://[^%s]+)") or stringValue
end

local function getDomainFromURL(url)
  if not url then
    return nil
  end

  local domain = url:match("^https?://([^/:?#]+)")
  return domain and domain:lower() or nil
end

local function matchDomain(domain, expected)
  if not domain then
    return false
  end

  domain = domain:lower()
  expected = expected:lower()

  return domain == expected
      or domain:sub(-(expected:len() + 1)) == "." .. expected
end

----------------------------------------------------------------------
-- Routing table lookup
----------------------------------------------------------------------

local function getRoute(context)
  for _, route in ipairs(ROUTES) do
    for _, domain in ipairs(route.domains or {}) do
      if matchDomain(context.domain, domain) then
        return route, "domain"
      end
    end

    if context.domain == nil then
      local title = context.title:lower()

      for _, expected in ipairs(route.titles or {}) do
        if title:find(expected:lower(), 1, true) then
          return route, "title"
        end
      end
    end
  end

  return nil
end

----------------------------------------------------------------------
-- Chrome URL
----------------------------------------------------------------------

local function getChromeURL()
  local ok, result = hs.osascript.applescript([[
        tell application "Google Chrome"
            if (count of windows) = 0 then
                return ""
            end if

            try
                return URL of active tab of front window
            on error
                return ""
            end try
        end tell
    ]])

  if ok and result and result ~= "" then
    return tostring(result)
  end

  return nil
end

----------------------------------------------------------------------
-- Firefox URL
----------------------------------------------------------------------

local function getAXAttribute(element, attribute)
  if not element then
    return nil
  end

  local ok, value = pcall(function()
    return element:attributeValue(attribute)
  end)

  return ok and value or nil
end

local function getFirefoxURLFromFocusedElement(axApp)
  local element = getAXAttribute(axApp, "AXFocusedUIElement")

  for _ = 1, 40 do
    if not element then
      break
    end

    if getAXAttribute(element, "AXRole") == "AXWebArea" then
      local url = getAXAttribute(element, "AXURL")
      if url then
        return normalizeURL(url)
      end
    end

    element = getAXAttribute(element, "AXParent")
  end

  return nil
end

local function getFirefoxURLFromWindow(axApp)
  local root = getAXAttribute(axApp, "AXFocusedWindow")
  if not root then
    return nil
  end

  local queue = { root }
  local position = 1
  local inspected = 0
  local maxElements = 1500

  while position <= #queue and inspected < maxElements do
    local element = queue[position]
    position = position + 1
    inspected = inspected + 1

    if getAXAttribute(element, "AXRole") == "AXWebArea" then
      local url = getAXAttribute(element, "AXURL")
      if url then
        return normalizeURL(url)
      end
    end

    local children = getAXAttribute(element, "AXChildren")
    if type(children) == "table" then
      for _, child in ipairs(children) do
        queue[#queue + 1] = child
      end
    end
  end

  return nil
end

local function getFirefoxURL(app)
  local axApp = hs.axuielement.applicationElement(app)

  if not axApp then
    return nil
  end

  return getFirefoxURLFromFocusedElement(axApp)
      or getFirefoxURLFromWindow(axApp)
end

----------------------------------------------------------------------
-- Current browser context
----------------------------------------------------------------------

local function getBrowserContext()
  local app = hs.application.frontmostApplication()

  if not app then
    return nil
  end

  local bundle = app:bundleID()

  if bundle ~= CHROME and bundle ~= FIREFOX then
    return nil
  end

  local window = hs.window.frontmostWindow()
  local title = window and window:title() or ""
  local url

  if bundle == CHROME then
    url = getChromeURL()
  elseif bundle == FIREFOX then
    url = getFirefoxURL(app)
  end

  return {
    app = app,
    bundle = bundle,
    title = title,
    url = url,
    domain = getDomainFromURL(url)
  }
end

----------------------------------------------------------------------
-- Emit browser shortcut
--
-- setFlags() is intentional. The trigger modifiers are still held by
-- the keyboard remapper, so we explicitly define the key's modifiers.
----------------------------------------------------------------------

local function postExactKeyEvent(key, flags, isDown, app)
  local event = hs.eventtap.event.newKeyEvent({}, key, isDown)
  event:setFlags(flags)
  event:post(app)
end

-- Serialize strokes so a quick release cannot post a second keyDown before
-- the first stroke's keyUp. Each queued stroke retains its destination app.
local shortcutQueue = {}
local shortcutInFlight = false

local function postNextShortcut()
  if shortcutInFlight or #shortcutQueue == 0 then
    return
  end

  local shortcut = table.remove(shortcutQueue, 1)
  shortcutInFlight = true
  postExactKeyEvent(shortcut.key, shortcut.flags, true, shortcut.app)

  hs.timer.doAfter(0.02, function()
    postExactKeyEvent(shortcut.key, shortcut.flags, false, shortcut.app)
    shortcutInFlight = false
    postNextShortcut()
  end)
end

local function postExactKeyStroke(key, flags, app)
  shortcutQueue[#shortcutQueue + 1] = { key = key, flags = flags, app = app }
  postNextShortcut()
end

----------------------------------------------------------------------
-- Shortcut helpers
----------------------------------------------------------------------

local MODIFIER_ORDER = { "cmd", "ctrl", "alt", "shift", "fn" }
local MODIFIER_LABELS = {
  cmd = "Cmd",
  ctrl = "Ctrl",
  alt = "Alt",
  shift = "Shift",
  fn = "Fn",
}

local function formatShortcutLabel(key, flags)
  local parts = {}

  for _, name in ipairs(MODIFIER_ORDER) do
    if flags[name] then
      parts[#parts + 1] = MODIFIER_LABELS[name]
    end
  end

  parts[#parts + 1] = key:upper()
  return table.concat(parts, "+")
end

----------------------------------------------------------------------
-- Trigger interception
----------------------------------------------------------------------

local eventTypes = hs.eventtap.event.types
local eventProperties = hs.eventtap.event.properties

-- hs.keycodes.map modifier names and the event flag each one sets.
local MODIFIER_FLAGS = {
  cmd = "cmd", rightcmd = "cmd",
  ctrl = "ctrl", rightctrl = "ctrl",
  alt = "alt", rightalt = "alt",
  shift = "shift", rightshift = "shift",
}

local heldTriggers, tapTriggers = {}, {}
for _, trigger in ipairs(TRIGGERS) do
  local keyCode = assert(
    hs.keycodes.map[trigger.key],
    "dictation-router: unknown trigger key: " .. tostring(trigger.key)
  )

  if trigger.tap then
    tapTriggers[keyCode] = {
      flag = assert(MODIFIER_FLAGS[trigger.key],
        "dictation-router: tap trigger is not a modifier: " .. trigger.key),
      label = trigger.key .. " tap",
    }
  else
    local flags = {}
    for _, modifier in ipairs(trigger.mods) do
      flags[modifier] = true
    end
    heldTriggers[keyCode] = {
      mods = trigger.mods,
      label = formatShortcutLabel(trigger.key, flags),
      ignoreImplicitFn = trigger.key:match("^f%d+$") ~= nil and not flags.fn,
    }
  end
end

local function findRoute(label, action)
  local context = getBrowserContext()
  local route, matchKind = nil, nil

  if context then
    route, matchKind = getRoute(context)
  end

  if not route then
    log("route -> OpenWhisper | passing original " .. label .. " through")
    return nil
  end

  log(string.format(
    "route -> %s%s | browser=%s | domain=%s | mode=%s | %s %s | emit %s",
    route.target,
    matchKind == "title" and " (title fallback)" or "",
    BROWSER_NAMES[context.bundle] or context.bundle,
    context.domain or "<none>",
    route.mode,
    action,
    label,
    formatShortcutLabel(route.key, route.flags)
  ))
  return route, context
end

-- Tap triggers only observe events; they never consume them.
local function handleTap(event)
  if event:getType() ~= eventTypes.flagsChanged then
    if pendingTap then
      log(pendingTap.label .. " cancelled by a key or click")
      pendingTap = nil
    end
    return
  end

  local keyCode = event:getKeyCode()
  local flags = event:getFlags()
  local trigger = tapTriggers[keyCode]
  local press = pendingTap
  pendingTap = nil

  if press and press.keyCode == keyCode and not flags[trigger.flag] then
    local elapsed = (hs.timer.absoluteTime() - press.startedAt) / 1e9
    if elapsed > TAP_MAX_SECONDS then
      log(string.format("%s ignored | held %.0f ms", trigger.label, elapsed * 1000))
      return
    end

    local route, context = findRoute(trigger.label, "pass")
    if route then
      postExactKeyStroke(route.key, route.flags, context.app)
    end
    return
  end

  -- Any other modifier change cancels a pending tap; a press that starts
  -- while another modifier is held is a chord, not a tap.
  if trigger and not press and flags:containExactly({ trigger.flag }) then
    pendingTap = {
      keyCode = keyCode,
      label = trigger.label,
      startedAt = hs.timer.absoluteTime(),
    }
  end
end

local function handleHeld(event)
  local keyCode = event:getKeyCode()
  local trigger = heldTriggers[keyCode]
  if not trigger then
    return false
  end

  local eventType = event:getType()
  local flags = event:getFlags()
  local isRepeat =
      event:getProperty(eventProperties.keyboardEventAutorepeat) ~= 0

  if eventType == eventTypes.keyUp then
    local press = activePress
    if not press or press.keyCode ~= keyCode then
      return false
    end
    activePress = nil

    local route = press.route
    if route.mode == "hold" then
      postExactKeyStroke(route.key, route.flags, press.app)
    elseif route.mode == "keyhold" then
      postExactKeyEvent(route.key, route.flags, false, press.app)
    end
    return true
  end

  -- Latch the selected route for the entire press. Repeats and duplicate
  -- downs must not restart recording or change the release destination.
  if isRepeat or activePress then
    return activePress ~= nil
  end

  -- getFlags() returns a separate Lua table; removing Fn here does not
  -- change the original event delivered to OpenWhisper.
  if trigger.ignoreImplicitFn then
    flags.fn = nil
  end

  if not flags:containExactly(trigger.mods) then
    log("input rejected | expected " .. trigger.label
      .. " | received " .. formatShortcutLabel(hs.keycodes.map[keyCode], flags))
    return false
  end

  local route, context = findRoute(trigger.label, "swallow")
  if not route then
    return false
  end

  activePress = { route = route, app = context.app, keyCode = keyCode }
  if route.mode == "keyhold" then
    postExactKeyEvent(route.key, route.flags, true, context.app)
  else
    postExactKeyStroke(route.key, route.flags, context.app)
  end
  return true
end

---@diagnostic disable-next-line: lowercase-global
dictationEventTap = hs.eventtap.new({
  eventTypes.keyDown,
  eventTypes.keyUp,
  eventTypes.flagsChanged,
  eventTypes.leftMouseDown,
  eventTypes.rightMouseDown,
  eventTypes.otherMouseDown,
}, function(event)
  local eventType = event:getType()

  if eventType ~= eventTypes.keyUp then
    handleTap(event)
  end

  if eventType ~= eventTypes.keyDown and eventType ~= eventTypes.keyUp then
    return false
  end

  return handleHeld(event)
end):start()
