import { create } from 'zustand'

export type ClassroomTab = 'modes' | 'devices' | 'plan'

interface UiState {
  selectedModeId: string | null
  classroomTab: ClassroomTab
  ackWarnings: string[]
  activeRunId: string | null
  editingDeviceId: string | null
  setSelectedModeId: (modeId: string | null) => void
  setClassroomTab: (tab: ClassroomTab) => void
  setAckWarnings: (codes: string[]) => void
  toggleAckWarning: (code: string) => void
  setActiveRunId: (runId: string | null) => void
  setEditingDeviceId: (deviceId: string | null) => void
  resetFlow: () => void
}

export const useUiStore = create<UiState>((set) => ({
  selectedModeId: null,
  classroomTab: 'modes',
  ackWarnings: [],
  activeRunId: null,
  editingDeviceId: null,
  setSelectedModeId: (modeId) => set({ selectedModeId: modeId }),
  setClassroomTab: (tab) => set({ classroomTab: tab }),
  setAckWarnings: (codes) => set({ ackWarnings: codes }),
  toggleAckWarning: (code) =>
    set((state) => ({
      ackWarnings: state.ackWarnings.includes(code)
        ? state.ackWarnings.filter((item) => item !== code)
        : [...state.ackWarnings, code],
    })),
  setActiveRunId: (runId) => set({ activeRunId: runId }),
  setEditingDeviceId: (deviceId) => set({ editingDeviceId: deviceId }),
  resetFlow: () =>
    set({
      selectedModeId: null,
      ackWarnings: [],
      activeRunId: null,
      editingDeviceId: null,
      classroomTab: 'modes',
    }),
}))
