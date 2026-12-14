import { afterEach, beforeEach, expect, test, vi } from 'vitest'
import { cleanup, render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter } from 'react-router-dom'
import Composer from './Composer'
import { requests, type Caps, type Submission } from './live'

vi.mock('../bridge', () => ({ api: async () => ({ items: [] }) }))
beforeEach(() => { window.visualLab = { platform: 'web', runtime: { request: async () => ({}), preview: async () => ({ data: '' }), media: async () => ({}) } } as any })
afterEach(() => { cleanup(); vi.unstubAllGlobals(); localStorage.clear() })

const caps: Caps = { turbo: false, h3Turbo: false, omni: false, fusedTurbo: false, flex: false, bf16: false, turboPrecision: 'int8',
  swap: { character: false, head: false, remove: false, scail: false }, stems: false, faceRefine: false, upscale: false, ace: false, moss: false,
  control: {}, camera: false, cutout: true, follow: {}, loras: false, flux3: false, h3image: false, kandinsky6: false, twoK: false, sound: {}, speech: {},
  title: false, imageUpscale: true }
const photo = (width: number, height: number) => ({ uri: 'artifact://s/images/a.png', sha256: 'a'.repeat(64), width, height })
const open = (ref: ReturnType<typeof photo>, onGenerate: (s: Submission) => Promise<void>, ready = caps) => render(<MemoryRouter>
  <Composer modality="image" caps={ready} progress={null} onGenerate={onGenerate} seed={{ kind: 'image', prompt: '', ref, mode: 'Escalar', nonce: 1 }} />
</MemoryRouter>)

test('image Escalar sends the photo with scale and detail only, and no prompt or model choice', async () => {
  const sent: Submission[] = []
  const user = userEvent.setup()
  open(photo(1024, 1024), async s => { sent.push(s) })
  const generate = await screen.findByRole('button', { name: /Generar/ })
  expect(screen.getByRole('textbox')).toHaveProperty('disabled', true)
  expect(screen.queryByRole('button', { name: /Formato/ })).toBeNull()
  await user.click(screen.getByRole('button', { name: 'Escala: ×2' }))
  await user.click(screen.getByRole('button', { name: '×4' }))
  await user.click(screen.getByRole('button', { name: 'Detalle: Normal' }))
  await user.click(screen.getByRole('button', { name: 'Creativo' }))
  await user.click(generate)
  await waitFor(() => expect(sent.length).toBe(1))
  expect(requests(sent[0])).toEqual([{ path: '/v1/jobs/upscale-image', operation: 'upscale_image',
    body: { image: photo(1024, 1024), scale: 4, creativity: 6, session_id: expect.any(String) } }])
})

test('image Escalar refuses a result above 32 Mi pixels before sending and hides itself when ImageSR is missing', async () => {
  const user = userEvent.setup()
  const sent: Submission[] = []
  open(photo(2048, 2048), async s => { sent.push(s) })
  await user.click(await screen.findByRole('button', { name: 'Escala: ×2' }))
  await user.click(screen.getByRole('button', { name: '×4' }))
  expect(screen.getByRole('alert').textContent).toMatch(/×4/)
  expect(screen.getByRole('button', { name: /Generar/ })).toHaveProperty('disabled', true)
  await user.click(screen.getByRole('button', { name: 'Escala: ×4' }))
  await user.click(screen.getByRole('button', { name: '×2' }))
  expect(screen.queryByRole('alert')).toBeNull()
  expect(sent.length).toBe(0)
})

test('the image mode menu offers Escalar only when Kandinsky ImageSR is installed', async () => {
  const user = userEvent.setup()
  for (const imageUpscale of [true, false]) {
    render(<MemoryRouter><Composer modality="image" caps={{ ...caps, imageUpscale }} progress={null} onGenerate={async () => {}} /></MemoryRouter>)
    await user.click(await screen.findByRole('button', { name: 'Modo: Crear' }))
    expect(screen.queryAllByRole('button', { name: 'Escalar' }).length).toBe(imageUpscale ? 1 : 0)
    cleanup()
  }
})
