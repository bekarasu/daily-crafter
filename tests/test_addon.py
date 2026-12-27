"""Runs the real addon code in Lua and decodes its output like the live bot does.

Needs a Lua 5.1-5.4 DLL: set LUA_DLL to its path, otherwise the Lua part is skipped.
"""
import ctypes
import itertools
import math
import os
import unittest
from pathlib import Path

import numpy as np

from pilot import protocol
from pilot.game import SAMPLE_ROW, find_pitch, read_cells

ADDON = Path(__file__).resolve().parent.parent / "addon" / "CrafterBridge" / "CrafterBridge.lua"
MOCK = r"""
BAG_BACKPACK, QUEST_REPEAT_DAILY, COMBAT_MECHANIC_FLAGS_STAMINA = 1, 1, 4
INTERACTION_NONE, INTERACTION_CONVERSATION, INTERACTION_QUEST, INTERACTION_CRAFT, INTERACTION_LOOT = 0, 14, 7, 21, 2
SET_MAP_RESULT_MAP_CHANGED = 1
EVENT_ADD_ON_LOADED, EVENT_PLAYER_ACTIVATED, EVENT_LOGOUT_DEFERRED = 65536, 589824, 131
DL_OVERLAY, DT_HIGH, TOPLEFT, CT_BACKDROP = 4, 2, 3, 11
GuiRoot = { GetWidth = function() return 3072 end }
colours, updates = {}, {}
EVENT_MANAGER = {
	RegisterForEvent = function() end, UnregisterForEvent = function() end,
	RegisterForUpdate = function(_, name, _, callback) updates[name] = callback end,
}
local function control()
	local methods = { SetCenterColor = function(self, r, g, b) assert(r == g and g == b) colours[self] = b end }
	return setmetatable(methods, { __index = function() return function() end end })
end
created = {}
WINDOW_MANAGER = {
	CreateTopLevelWindow = control,
	CreateControl = function() created[#created + 1] = control() return created[#created] end,
}
function GetWorldName() return "EU Megaserver" end
function GetTimeStamp() return 1000000 end
function GetTimeUntilNextDailyLoginRewardClaimS() return 3600 end
function GetNumCharacters() return 2 end
function GetCharacterInfo(i)
	return i == 1 and "Ann O'Dor^Fx" or "Bram^Mx", 1, 50, 1, 1, 1, i == 1 and "8798292123456789" or "8798292000000042", i
end
function GetLocationName(i) return i == 1 and "Alinor" or "Summerset" end
function GetCurrentCharacterId() return "8798292000000042" end
function HasCompletedQuest(id) return id == 5249 or id == 5310 end
function GetUIGlobalScale() return 1.25 end
function GetFrameTimeMilliseconds() return 1000 end
SCENE_MANAGER = { IsShowing = function(_, scene) return scene == "hud" end }
function GetUnitRawWorldPosition() return 1011, 146161, 1234, 341851 end
function GetNormalizedWorldPosition(_, x, _, z) return (x - 140000) / 40000, (z - 330000) / 40000 end
function SetMapToPlayerLocation() return 0 end
function GetCurrentMapId() return 1430 end
function GetGameCameraInteractableActionInfo() return "Use", "Cooking Fire^n", false, false, 0, 0, "", false end
function zo_strformat(_, text) return (text:gsub("%^.*", "")) end
function IsGameCameraUIModeActive() return false end
function IsPlayerMoving() return true end
function IsUnitInCombat() return false end
function IsUnitDead() return false end
function IsMounted() return false end
function ZO_CraftingUtils_IsPerformingCraftProcess() return false end
function GetUnitPower() return 9000, 12000, 12000 end
function GetPlayerCameraHeading() return math.pi / 2 end
function GetCraftingInteractionType() return 5 end
function GetInteractionType() return INTERACTION_CRAFT end
function GetNumBagFreeSlots() return 88 end
function GetJournalQuestRepeatType(i) return i == 9 and 0 or QUEST_REPEAT_DAILY end
function GetJournalQuestIsComplete(i) return i == 3 end
function GetJournalQuestNumConditions() return 1 end
function GetJournalQuestConditionInfo(i)
	return i == 4 and "Deliver Goods" or "Craft Things", 0, 1, false, false, false, true, i == 5 and 45 or 1
end
WritCreater = {
	GetSettings = function() return { autoCraft = true, autoAccept = true, exitWhenDone = true } end,
	writSearch = function() return { [1] = 2, [2] = 3, [3] = 4, [4] = 5, [7] = 9 } end,
	writCompleteStrings = function() return { Deliver = "Deliver" } end,
}
"""


def run_lua(code):
    lua = ctypes.CDLL(os.environ["LUA_DLL"])
    lua.luaL_newstate.restype = ctypes.c_void_p
    lua.lua_tolstring.restype = ctypes.c_char_p
    lua.lua_tolstring.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_void_p]
    lua.luaL_openlibs.argtypes = [ctypes.c_void_p]
    lua.luaL_loadstring.argtypes = [ctypes.c_void_p, ctypes.c_char_p]
    state = lua.luaL_newstate()
    lua.luaL_openlibs(state)
    failed = lua.luaL_loadstring(state, code.encode())
    if not failed:
        if hasattr(lua, "lua_pcallk"):
            lua.lua_pcallk.argtypes = [ctypes.c_void_p] + [ctypes.c_int] * 3 + [ctypes.c_ssize_t, ctypes.c_void_p]
            failed = lua.lua_pcallk(state, 0, 1, 0, 0, None)
        else:
            lua.lua_pcall.argtypes = [ctypes.c_void_p] + [ctypes.c_int] * 3
            failed = lua.lua_pcall(state, 0, 1, 0)
    text = lua.lua_tolstring(state, -1, None).decode()
    if failed:
        raise RuntimeError(text)
    return text


@unittest.skipUnless(os.environ.get("LUA_DLL"), "LUA_DLL is not set")
class AddonTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        code = MOCK + ADDON.read_text(encoding="utf-8") + """
            CrafterBridge.OnLoaded(nil, "CrafterBridge")
            CrafterBridge.UpdateRoster()
            CrafterBridge.OnLogoutDeferred(nil, 20000, false)
            updates.CrafterBridge()
            local parts = {}
            for i, cell in ipairs(created) do parts[i] = string.format("%d", colours[cell]) end
            return table.concat(parts, " ")"""
        cls.cells = [int(cell) for cell in run_lua(code).split()]

    def test_bot_understands_the_addon(self):
        state = protocol.decode(self.cells, 1.0)
        self.assertIsNotNone(state)
        self.assertEqual((state.x, state.y, state.z), (1461.61, 12.34, 3418.51))
        self.assertAlmostEqual(state.bearing, 1.5 * math.pi, 3)     # ESO headings grow to the west
        self.assertEqual(state.writs, (0, 1, 2, 2, 2, 0, 0, 0))
        self.assertEqual((state.station, state.interaction), (5, protocol.CRAFTING))
        self.assertEqual((state.target, state.free_slots, state.map_id), ("Cooking Fire", 88, 1430))
        self.assertTrue(state.hud and state.moving and state.helper_ready and state.has_target)
        self.assertFalse(state.ui_mode or state.dead or state.target_criminal)
        self.assertAlmostEqual(state.map_x, 6161 / 40000, 6)
        self.assertAlmostEqual(state.map_sx, 1 / 400, 7)
        self.assertAlmostEqual(state.stamina, 0.75, 2)
        self.assertEqual(state.character, 42)
        self.assertTrue(state.certified and state.logging_out)

    def test_roster(self):
        text = run_lua(MOCK + ADDON.read_text(encoding="utf-8") + """
            CrafterBridge.OnLoaded(nil, "CrafterBridge")
            CrafterBridge.UpdateRoster()
            updates.CrafterBridge()
            -- Seen live: the last frames of a logout have no position.
            function GetUnitRawWorldPosition() return 0, 0, 0, 0 end
            function GetFrameTimeMilliseconds() return 60000 end
            updates.CrafterBridge()
            local r = CrafterBridgeRoster
            local seen = r.seen["8798292000000042"]
            return table.concat({ r.world, r.resetAt, #r.characters, r.characters[1].name, r.characters[1].id,
                r.characters[1].location, seen.certified, seen.zone, seen.x, seen.z }, "|")""")
        self.assertEqual(text, "EU Megaserver|1003600|2|Ann O'Dor|8798292123456789|Alinor|2|1011|146161|341851")

    def test_strip_is_found_at_any_ui_size_and_through_filters(self):
        plain = [(0, 0, 0), (255, 255, 255)]
        # BGR as captured in the live game with a colour filter active
        filtered = [(2, 2, 9), (255, 255, 255)]
        dull = [(60, 60, 60), (190, 190, 190)]
        for pitch, colours in itertools.product((4, 3, 3.333, 4.8), (plain, filtered, dull)):
            with self.subTest(pitch=pitch, colours=colours):
                width = int(pitch * protocol.TOTAL_CELLS) + 60
                pixels = np.full((20, width, 4), 90, np.uint8)
                for i, cell in enumerate(self.cells):
                    left, right = round(i * pitch), round((i + 1) * pitch)
                    pixels[:8, left:right, :3] = colours[cell]
                found = find_pitch(pixels)
                self.assertIsNotNone(found)
                state = protocol.decode(read_cells(pixels, found, SAMPLE_ROW), 0.0)
                self.assertEqual(state.target, "Cooking Fire")


if __name__ == "__main__":
    unittest.main()
