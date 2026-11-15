-- Mocked cycling and backend tests; no Hammerspoon/GUI session required.
local root = (debug.getinfo(1, "S").source:sub(2):match("^(.*)/") or ".") .. "/.."
package.path = root .. "/?.lua;" .. package.path

local now, focused_id = 0, nil
local taps, bindings, focused, filters = {}, {}, {}, {}
local function lifecycle(callback)
  return {
    callback = callback,
    start = function(self) self.active = true; return self end,
    stop = function(self) self.active = false end,
  }
end

hs = {
  eventtap = {
    event = { types = { flagsChanged = 1 } },
    checkKeyboardModifiers = function() return { cmd = true, alt = true } end,
    new = function(_, callback)
      local tap = lifecycle(callback)
      table.insert(taps, tap)
      return tap
    end,
  },
  timer = {
    secondsSinceEpoch = function() return now end,
    delayed = { new = function(_, callback) return lifecycle(callback) end },
  },
  hotkey = { bind = function(_, key, callback) bindings[key] = callback end },
  alert = { show = function(message) error(message) end },
}

local window_cycle = require("lib.window-cycle")
local def = { name = "Test", bundle_id = "test.app" }

local function equal(actual, expected)
  assert(table.concat(actual, ",") == table.concat(expected, ","),
    "expected " .. table.concat(expected, ",") .. "; got " .. table.concat(actual, ","))
end

local function fixture(preference, windows, history, presorted, asynchronous)
  local cycle, pending
  focused = {}
  cycle = window_cycle.new({
    modifiers = { "cmd", "alt" },
    prefer_visible_first = preference,
    presorted = presorted,
    resolve = function(_, done)
      if asynchronous then pending = done else done(windows) end
    end,
    focus = function(window)
      focused_id = window.id
      table.insert(focused, window.id)
      cycle.observe_focus(window.id)
    end,
  })
  for _, id in ipairs(history or {}) do cycle.observe_focus(id) end
  return cycle, function() pending(windows) end
end

local windows = {
  { id = 1, visible = true }, { id = 2, visible = false },
  { id = 3, visible = true }, { id = 4, visible = false },
}

-- Visible-first is the default; false interleaves visible/hidden by MRU.
for _, mode in ipairs({ "default", true, false }) do
  local preference = mode
  if mode == "default" then preference = nil end
  local cycle = fixture(preference, windows, { 4, 3, 1, 2, 99 })
  for _ = 1, 4 do cycle.press("T", def) end
  equal(focused, mode == false and { 2, 1, 3, 4 } or { 1, 3, 2, 4 })
  cycle.release()
end

-- Skip the focused window, including when it is the only visible candidate.
for _, preference in ipairs({ true, false }) do
  local cycle = fixture(preference, {
    { id = 1, visible = true }, { id = 2, visible = false },
  }, { 2, 1 })
  cycle.press("T", def)
  equal(focused, { 2 })
  cycle.release()
end

-- Release through the event tap commits only the final target. Intermediate
-- focus events, including late events, must not change the saved MRU order.
local cycle = fixture(false, windows, { 4, 3, 2, 1, 99 })
for _ = 1, 3 do cycle.press("T", def) end
equal(focused, { 1, 2, 3 })
taps[#taps].callback({ getFlags = function() return { cmd = true } end })
assert(not taps[#taps].active)
cycle.observe_focus(2)
cycle.observe_focus(99)
for _ = 1, 3 do cycle.press("T", def) end
equal(focused, { 1, 2, 3, 3, 1, 2 })
cycle.release()
now = now + 2

-- Unknown windows preserve resolver order within their visibility group.
cycle = fixture(false, { windows[4], windows[2], windows[1] }, { 99 })
for _ = 1, 3 do cycle.press("T", def) end
equal(focused, { 4, 2, 1 })
cycle.release()

-- Visibility changes during a held cycle do not reorder its snapshot.
local changing_windows = {
  { id = 1, visible = true }, { id = 2, visible = false },
  { id = 3, visible = true },
}
cycle = fixture(true, changing_windows, { 3, 2, 1, 99 })
cycle.press("T", def)
changing_windows[2].visible = true
cycle.press("T", def)
cycle.press("T", def)
equal(focused, { 1, 3, 2 })
cycle.release()

-- Native visible-first keeps its existing presorted z-order.
cycle = fixture(true, { windows[3], windows[1], windows[2] }, { 1, 2, 99 }, true)
for _ = 1, 3 do cycle.press("T", def) end
equal(focused, { 3, 1, 2 })
cycle.release()

-- Async resolution keeps queued presses and still commits after release.
local complete
cycle, complete = fixture(false, windows, { 4, 3, 2, 1, 99 }, false, true)
cycle.press("T", def)
cycle.press("T", def)
cycle.release()
complete()
equal(focused, { 2 })
cycle.press("T", def)
complete()
equal(focused, { 2, 1 })
cycle.release()

-- Empty lists and an already-focused sole window do not request focus.
for _, candidates in ipairs({ {}, { windows[1] } }) do
  cycle = fixture(false, candidates, { 1 })
  cycle.press("T", def)
  cycle.release()
  equal(focused, {})
end

-- Exercise the actual native backend, including cross-Space discovery.
local app = { pid = function() return 10 end }
local other_app = { pid = function() return 20 end }
local native_windows = {}
for id = 1, 5 do
  native_windows[id] = {
    id = function() return id end,
    isStandard = function() return id ~= 5 end,
    application = function() return app end,
    focus = function()
      focused_id = id
      table.insert(focused, id)
      for _, filter in ipairs(filters) do
        if filter.callback then filter.callback(native_windows[id]) end
      end
    end,
  }
end
native_windows[99] = {
  id = function() return 99 end,
  isStandard = function() return true end,
  application = function() return other_app end,
}
function app:allWindows()
  return { native_windows[2], native_windows[3], native_windows[1] }
end
hs.application = {
  get = function() return app end,
  launchOrFocusByBundleID = function() error("unexpected launch") end,
}
hs.window = {
  focusedWindow = function() return native_windows[focused_id] end,
  _orderedwinids = function() return { 99, 1, 3 } end,
  filter = {
    windowFocused = "focused",
    new = function(allow_all)
      assert(allow_all == true)
      local filter = {}
      function filter:subscribe(event, callback)
        assert(event == "focused")
        self.callback = callback
      end
      function filter:getWindows()
        return { native_windows[4], native_windows[5], native_windows[99],
          native_windows[2], native_windows[3], native_windows[1] }
      end
      function filter:unsubscribeAll() self.callback = nil end
      table.insert(filters, filter)
      return filter
    end,
  },
}
APPS = { T = def }

RUN_OR_RAISE_CONFIG = { prefer_visible_first = true }
focused_id, focused = 99, {}
dofile(root .. "/run-or-raise.lua")
assert(#filters == 0)
for _ = 1, 3 do bindings.T() end
equal(focused, { 1, 3, 2 })
taps[#taps].callback({ getFlags = function() return {} end })

RUN_OR_RAISE_CONFIG = { prefer_visible_first = false }
focused_id, focused = 99, {}
dofile(root .. "/run-or-raise.lua")
local filter = filters[#filters]
filter.callback(native_windows[1])
filter.callback(native_windows[4]) -- Not returned by app:allWindows().
filter.callback(native_windows[99])
for _ = 1, 4 do bindings.T() end
equal(focused, { 4, 1, 3, 2 }) -- Other app and nonstandard windows excluded.
taps[#taps].callback({ getFlags = function() return {} end })
hs.shutdownCallback()
assert(filter.callback == nil)

-- Exercise the AeroSpace backend's config and event-stream wiring.
local aerospace_callback, stopped
package.loaded["lib.aerospace"] = {
  available = function() return true end,
  list_windows = function(opts, done)
    assert(opts.bundle_id == "org.alacritty")
    done(windows)
  end,
  focus_window = function(id, done)
    table.insert(focused, id)
    aerospace_callback({ _event = "focus-changed", windowId = id })
    done()
  end,
  subscribe = function(events, callback)
    equal(events, { "focus-changed" })
    aerospace_callback = callback
    return { stop = function() stopped = true end }
  end,
}
for _, preference in ipairs({ true, false }) do
  RUN_OR_RAISE_CONFIG = { prefer_visible_first = preference }
  focused, stopped = {}, false
  dofile(root .. "/run-or-raise-aerospace.lua")
  for _, id in ipairs({ 4, 3, 1, 2, 99 }) do
    aerospace_callback({ _event = "focus-changed", windowId = id })
  end
  for _ = 1, 4 do bindings.T() end
  equal(focused, preference and { 1, 3, 2, 4 } or { 2, 1, 3, 4 })
  taps[#taps].callback({ getFlags = function() return {} end })
  hs.shutdownCallback()
  assert(stopped)
end

print("Window-cycle and run-or-raise tests passed")
