-- Draws the current game state as one row of solid cells in the top left corner.
-- Every cell is one bit, black or white: display filters shift colours, sometimes differently
-- across the screen, but leave these two at the ends of the scale.
-- The layout must stay in step with pilot/protocol.py.

CrafterBridge = {}
local Bridge = CrafterBridge

local NAME = "CrafterBridge"
local CELL_HEIGHT_PX = 8
local MAX_CELL_PX = 4
local MAGIC = 0xE50C7A
local VERSION = 4
local TARGET_BYTES = 32
local PAYLOAD_CELLS = 600
local CHECKSUM_CELLS = 16
local TOTAL_CELLS = PAYLOAD_CELLS + CHECKSUM_CELLS
local CHECKSUM_MOD = 65521

local SLOW_INTERVAL_MS = 200
local TWO_PI = 2 * math.pi
local floor = math.floor

local WRIT_NONE, WRIT_CRAFT, WRIT_READY = 0, 1, 2
-- QUEST_CONDITION_TYPE_ADVANCE_COMPLETABLE_SIBLINGS: the "deliver" step is active.
local CONDITION_DELIVER = 45
-- Smith, provisioner, woodworker, clothier, enchanter, alchemist. Boards stay empty without them.
local CERTIFICATIONS = { 5249, 5289, 5302, 5310, 5314, 5315 }

local window
local cells = {}
local shown = {}
local sequence = 0
local lastSlow = -SLOW_INTERVAL_MS

local writs = { 0, 0, 0, 0, 0, 0, 0 }
local helperReady = false
local characterKey = 0
local logoutAt = 0
local me
local mapInfo = { id = 0, x = 0, z = 0, sx = 0, sz = 0 }

---------------------------------------------------------------------------
-- Bit packing
---------------------------------------------------------------------------
local out = {}
local outCount = 0

local function put(value, width)
	value = floor(value or 0)
	local limit = 2 ^ width
	if value < 0 then value = 0 elseif value >= limit then value = limit - 1 end
	for i = width - 1, 0, -1 do
		outCount = outCount + 1
		out[outCount] = floor(value / 2 ^ i) % 2
	end
end

local function fraction(value)
	return (value or 0) * 16777215 + 0.5
end

---------------------------------------------------------------------------
-- State collection
---------------------------------------------------------------------------
local function isReadyToDeliver(questIndex)
	if GetJournalQuestIsComplete(questIndex) then return true end
	local deliverText = WritCreater.writCompleteStrings and WritCreater.writCompleteStrings()["Deliver"]
	for i = 1, GetJournalQuestNumConditions(questIndex, 1) do
		local text, _, _, _, _, _, _, conditionType = GetJournalQuestConditionInfo(questIndex, 1, i)
		if text and text ~= "" then
			if conditionType == CONDITION_DELIVER then return true end
			if deliverText and string.find(text, deliverText, 1, true) then return true end
		end
	end
	return false
end

local function scanWrits()
	for craft = 1, 7 do writs[craft] = WRIT_NONE end
	helperReady = false
	if not (WritCreater and WritCreater.writSearch and WritCreater.GetSettings) then return end
	local settings = WritCreater:GetSettings()
	helperReady = settings and settings.autoCraft and settings.autoAccept and settings.exitWhenDone and true or false
	for craft, questIndex in pairs(WritCreater.writSearch()) do
		if writs[craft] and GetJournalQuestRepeatType(questIndex) == QUEST_REPEAT_DAILY then
			writs[craft] = isReadyToDeliver(questIndex) and WRIT_READY or WRIT_CRAFT
		end
	end
end

-- Normalised map position plus map units per 10 m, so that the bot can turn
-- old map coordinates into world coordinates.
local function scanMap(zoneId, x, y, z)
	if ZO_WorldMap_IsWorldMapShowing and ZO_WorldMap_IsWorldMapShowing() then return end
	if SetMapToPlayerLocation() == SET_MAP_RESULT_MAP_CHANGED then
		CALLBACK_MANAGER:FireCallbacks("OnWorldMapChanged")
	end
	local nx, nz = GetNormalizedWorldPosition(zoneId, x, y, z)
	local fx, fz = GetNormalizedWorldPosition(zoneId, x + 1000, y, z + 1000)
	mapInfo.id = GetCurrentMapId() or 0
	mapInfo.x, mapInfo.z = nx, nz
	mapInfo.sx, mapInfo.sz = fx - nx, fz - nz
end

local function interactionCode()
	local kind = GetInteractionType()
	if kind == INTERACTION_NONE then return 0 end
	if kind == INTERACTION_CONVERSATION or kind == INTERACTION_QUEST then return 1 end
	if kind == INTERACTION_CRAFT then return 2 end
	if kind == INTERACTION_LOOT then return 3 end
	return 4
end

local function flag(condition, bit)
	return condition and 2 ^ bit or 0
end

---------------------------------------------------------------------------
-- Characters: saved to disk by the game on logout, read by pilot/roster.py
---------------------------------------------------------------------------
function Bridge.UpdateRoster()
	CrafterBridgeRoster = CrafterBridgeRoster or {}
	local roster = CrafterBridgeRoster
	roster.world = GetWorldName()
	roster.resetAt = GetTimeStamp() + GetTimeUntilNextDailyLoginRewardClaimS()
	roster.characters = {}
	for i = 1, GetNumCharacters() do
		local name, _, level, _, _, _, id, locationId = GetCharacterInfo(i)
		roster.characters[i] = {
			id = id,
			name = zo_strformat("<<1>>", name),
			level = level,
			location = zo_strformat("<<1>>", GetLocationName(locationId)),
		}
	end

	local id = GetCurrentCharacterId()
	characterKey = tonumber(string.sub(id, -9)) or 0
	local certified = 0
	for _, questId in ipairs(CERTIFICATIONS) do
		if HasCompletedQuest(questId) then certified = certified + 1 end
	end
	roster.seen = roster.seen or {}
	me = { certified = certified }
	roster.seen[id] = me
end

-- Outside of towns the game counts down before it logs out.
function Bridge.OnLogoutDeferred(_, milliseconds)
	logoutAt = GetFrameTimeMilliseconds() + milliseconds
end

---------------------------------------------------------------------------
-- Frame
---------------------------------------------------------------------------
function Bridge.BuildCells(nowMs)
	local zoneId, x, y, z = GetUnitRawWorldPosition("player")
	if nowMs - lastSlow >= SLOW_INTERVAL_MS then
		lastSlow = nowMs
		scanWrits()
		scanMap(zoneId, x, y, z)
		-- While logging out the position is all zeros.
		if me and zoneId ~= 0 then me.zone, me.x, me.z = zoneId, x, z end
	end

	local action, name, blocked, _, _, _, _, criminal = GetGameCameraInteractableActionInfo()
	local hasTarget = action ~= nil and name ~= nil and name ~= ""
	name = hasTarget and zo_strformat("<<1>>", name) or ""

	local flags = flag(SCENE_MANAGER:IsShowing("hud"), 0)
		+ flag(SCENE_MANAGER:IsShowing("hudui"), 1)
		+ flag(IsGameCameraUIModeActive(), 2)
		+ flag(IsPlayerMoving(), 3)
		+ flag(IsUnitInCombat("player"), 4)
		+ flag(IsUnitDead("player"), 5)
		+ flag(IsMounted(), 6)
		+ flag(ZO_CraftingUtils_IsPerformingCraftProcess(), 7)
		+ flag(hasTarget, 8)
		+ flag(hasTarget and blocked, 9)
		+ flag(hasTarget and criminal, 10)
		+ flag(helperReady, 11)
		+ flag(me and me.certified > 0, 12)
		+ flag(nowMs < logoutAt, 13)

	local stamina, staminaMax = GetUnitPower("player", COMBAT_MECHANIC_FLAGS_STAMINA or POWERTYPE_STAMINA)
	sequence = (sequence + 1) % 256

	outCount = 0
	put(MAGIC, 24)
	put(VERSION, 8)
	put(sequence, 8)
	put(zoneId, 16)
	put(x, 24)
	put(y + 8388608, 24)
	put(z, 24)
	put((GetPlayerCameraHeading() % TWO_PI) / TWO_PI * 65536, 16)
	put(flags, 16)
	put(GetCraftingInteractionType(), 4)
	put(interactionCode(), 4)
	for craft = 1, 7 do put(writs[craft], 2) end
	put(0, 2)
	put(GetNumBagFreeSlots(BAG_BACKPACK), 8)
	put(mapInfo.id, 16)
	put(fraction(mapInfo.x), 24)
	put(fraction(mapInfo.z), 24)
	put(fraction(mapInfo.sx), 24)
	put(fraction(mapInfo.sz), 24)
	put(staminaMax and staminaMax > 0 and stamina / staminaMax * 255 or 0, 8)
	put(characterKey, 32)
	for i = 1, TARGET_BYTES do put(string.byte(name, i) or 0, 8) end

	local checksum = 0
	for i = 1, PAYLOAD_CELLS do
		checksum = (checksum * 33 + out[i] + 1) % CHECKSUM_MOD
	end
	put(checksum, CHECKSUM_CELLS)
	return out
end

local layout
local laidOutScale

local function draw()
	if GetUIGlobalScale() ~= laidOutScale then layout() end
	local values = Bridge.BuildCells(GetFrameTimeMilliseconds())
	for i = 1, TOTAL_CELLS do
		local value = values[i]
		if shown[i] ~= value then
			shown[i] = value
			cells[i]:SetCenterColor(value, value, value, 1)
		end
	end
end

---------------------------------------------------------------------------
-- Setup
---------------------------------------------------------------------------
function layout()
	laidOutScale = GetUIGlobalScale()
	local screenPx = GuiRoot:GetWidth() * laidOutScale
	local width = math.min(MAX_CELL_PX, floor(screenPx / TOTAL_CELLS)) / laidOutScale
	local height = CELL_HEIGHT_PX / laidOutScale
	window:SetDimensions(width * TOTAL_CELLS, height)
	for i = 1, TOTAL_CELLS do
		cells[i]:ClearAnchors()
		cells[i]:SetAnchor(TOPLEFT, window, TOPLEFT, (i - 1) * width, 0)
		cells[i]:SetDimensions(width, height)
	end
end

local function createStrip()
	window = WINDOW_MANAGER:CreateTopLevelWindow(NAME .. "Strip")
	window:SetAnchor(TOPLEFT, GuiRoot, TOPLEFT, 0, 0)
	window:SetMouseEnabled(false)
	window:SetDrawLayer(DL_OVERLAY)
	window:SetDrawTier(DT_HIGH)
	window:SetDrawLevel(10000)
	for i = 1, TOTAL_CELLS do
		local cell = WINDOW_MANAGER:CreateControl(nil, window, CT_BACKDROP)
		cell:SetEdgeColor(0, 0, 0, 0)
		cell:SetCenterColor(0, 0, 0, 1)
		cells[i] = cell
	end
	layout()
end

function Bridge.OnLoaded(_, addOnName)
	if addOnName ~= NAME then return end
	EVENT_MANAGER:UnregisterForEvent(NAME, EVENT_ADD_ON_LOADED)
	createStrip()
	EVENT_MANAGER:RegisterForUpdate(NAME, 0, draw)
	EVENT_MANAGER:RegisterForEvent(NAME, EVENT_PLAYER_ACTIVATED, Bridge.UpdateRoster)
	EVENT_MANAGER:RegisterForEvent(NAME, EVENT_LOGOUT_DEFERRED, Bridge.OnLogoutDeferred)
end

EVENT_MANAGER:RegisterForEvent(NAME, EVENT_ADD_ON_LOADED, Bridge.OnLoaded)
