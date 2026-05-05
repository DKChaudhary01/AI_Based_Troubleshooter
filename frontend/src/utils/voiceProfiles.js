export const DEFAULT_VOICE_PROFILE = 'japanese_bright'
export const DEFAULT_VOICE_ENGINE = 'auto'

export const VOICE_PROFILE_OPTIONS = [
  {
    value: 'japanese_bright',
    label: 'Bright Japanese English',
    group: 'Young women',
    description: 'Cute, bright, young-adult English with a Japanese accent preference.',
    previewText: 'Hi, I am ready to help. Let us get your PC working again.',
    preferBrowser: true,
    backendVoice: 'shimmer',
    rate: 0.96,
    pitch: 1.14,
    accent: 'japanese',
    gender: 'f',
    style: 'bright',
    confirmation:
      'Voice replies are now set to Bright Japanese English. I will prefer a Japanese-accented system voice when Windows has one, and otherwise fall back to the closest soft voice.',
  },
  {
    value: 'tokyo_student',
    label: 'Tokyo Student',
    group: 'Young women',
    description: 'Lighter and slightly playful, still clear in English.',
    previewText: 'Okay, I am on it. Show me the problem and I will walk through it with you.',
    preferBrowser: true,
    backendVoice: 'shimmer',
    rate: 1,
    pitch: 1.18,
    accent: 'japanese',
    gender: 'f',
    style: 'playful',
    confirmation: 'Voice replies are now set to Tokyo Student.',
  },
  {
    value: 'anime_companion',
    label: 'Anime Companion',
    group: 'Young women',
    description: 'A lively anime-inspired helper voice, still understandable in English.',
    previewText: 'Let us do this together. I can help fix the issue step by step.',
    preferBrowser: true,
    backendVoice: 'nova',
    rate: 1.02,
    pitch: 1.2,
    accent: 'japanese',
    gender: 'f',
    style: 'sparkly',
    confirmation: 'Voice replies are now set to Anime Companion.',
  },
  {
    value: 'cozy_streamer',
    label: 'Cozy Streamer',
    group: 'Young women',
    description: 'Warm, friendly, internet-native, and easy to listen to.',
    previewText: 'No stress. We will fix this together and keep it simple.',
    preferBrowser: false,
    backendVoice: 'nova',
    rate: 1,
    pitch: 1.08,
    accent: 'english',
    gender: 'f',
    style: 'warm',
    confirmation: 'Voice replies are now set to Cozy Streamer.',
  },
  {
    value: 'sol_inspired',
    label: 'Sol-Inspired',
    group: 'OpenAI-inspired',
    description: 'Savvy and relaxed, tuned to feel closer to the ChatGPT app voice style using the nearest supported OpenAI API voice.',
    previewText: 'Hey, I am here and ready. Tell me what is going on, and we will sort it out together.',
    preferBrowser: false,
    backendVoice: 'marin',
    rate: 0.98,
    pitch: 0.98,
    accent: 'english',
    gender: 'n',
    style: 'relaxed',
    confirmation: 'Voice replies are now set to Sol-Inspired, using the closest supported OpenAI API voice style.',
  },
  {
    value: 'soft_english',
    label: 'Soft English',
    group: 'Women',
    description: 'A gentle adult English reply voice with a warmer tone.',
    previewText: 'I am here with you. Tell me what happened and I will help sort it out.',
    preferBrowser: false,
    backendVoice: 'shimmer',
    rate: 0.98,
    pitch: 1.06,
    accent: 'english',
    gender: 'f',
    style: 'soft',
    confirmation: 'Voice replies are now set to Soft English.',
  },
  {
    value: 'british_lady',
    label: 'British Lady',
    group: 'Women',
    description: 'Polished, clear, and slightly formal British-style English.',
    previewText: 'Right, let us take a proper look and sort this out cleanly.',
    preferBrowser: true,
    backendVoice: 'alloy',
    rate: 0.97,
    pitch: 0.98,
    accent: 'british',
    gender: 'f',
    style: 'elegant',
    confirmation: 'Voice replies are now set to British Lady.',
  },
  {
    value: 'warm_storyteller',
    label: 'Warm Storyteller',
    group: 'Women',
    description: 'Comforting narration with a slower and steadier pace.',
    previewText: 'Take a breath. We can fix this one careful step at a time.',
    preferBrowser: false,
    backendVoice: 'fable',
    rate: 0.92,
    pitch: 0.98,
    accent: 'english',
    gender: 'f',
    style: 'calm',
    confirmation: 'Voice replies are now set to Warm Storyteller.',
  },
  {
    value: 'cinematic_heroine',
    label: 'Cinematic Heroine',
    group: 'Inspired styles',
    description: 'Movie-trailer energy without imitating a real actor.',
    previewText: 'The path is clear. We know the problem, and now we solve it.',
    preferBrowser: false,
    backendVoice: 'sage',
    rate: 0.95,
    pitch: 1.04,
    accent: 'english',
    gender: 'f',
    style: 'cinematic',
    confirmation: 'Voice replies are now set to Cinematic Heroine.',
  },
  {
    value: 'space_captain',
    label: 'Space Captain',
    group: 'Inspired styles',
    description: 'Commanding sci-fi captain style, original and non-imitative.',
    previewText: 'Systems checked. We have a fault, and I am ready to guide the repair.',
    preferBrowser: false,
    backendVoice: 'echo',
    rate: 0.94,
    pitch: 0.96,
    accent: 'english',
    gender: 'f',
    style: 'commanding',
    confirmation: 'Voice replies are now set to Space Captain.',
  },
  {
    value: 'polished_assistant',
    label: 'Polished Assistant',
    group: 'Neutral',
    description: 'Clean and professional, good for daily use.',
    previewText: 'Ready when you are. Tell me what you want to do on this PC.',
    preferBrowser: false,
    backendVoice: 'alloy',
    rate: 1,
    pitch: 1,
    accent: 'english',
    gender: 'n',
    style: 'clean',
    confirmation: 'Voice replies are now set to Polished Assistant.',
  },
  {
    value: 'neutral',
    label: 'Neutral English',
    group: 'Neutral',
    description: 'Clear and balanced default reply voice.',
    previewText: 'Hello. I am ready to help with a desktop task or a Windows issue.',
    preferBrowser: false,
    backendVoice: 'alloy',
    rate: 1,
    pitch: 1,
    accent: 'english',
    gender: 'n',
    style: 'balanced',
    confirmation: 'Voice replies are now set to Neutral English.',
  },
  {
    value: 'crisp_operator',
    label: 'Crisp Operator',
    group: 'Neutral',
    description: 'Sharper diction and faster response energy.',
    previewText: 'Understood. I will focus on the fastest safe next step.',
    preferBrowser: false,
    backendVoice: 'ash',
    rate: 1.03,
    pitch: 0.96,
    accent: 'english',
    gender: 'n',
    style: 'crisp',
    confirmation: 'Voice replies are now set to Crisp Operator.',
  },
  {
    value: 'friendly_student',
    label: 'Friendly Student',
    group: 'Young men',
    description: 'Young male voice with an easy, upbeat tone.',
    previewText: 'Hey, we can fix this. Show me the error and I will help.',
    preferBrowser: false,
    backendVoice: 'ash',
    rate: 1.02,
    pitch: 1.06,
    accent: 'english',
    gender: 'm',
    style: 'friendly',
    confirmation: 'Voice replies are now set to Friendly Student.',
  },
  {
    value: 'calm_mentor',
    label: 'Calm Mentor',
    group: 'Men',
    description: 'Steady, reassuring, and easy to trust during troubleshooting.',
    previewText: 'No rush. We will go one step at a time and keep this stable.',
    preferBrowser: false,
    backendVoice: 'echo',
    rate: 0.94,
    pitch: 0.92,
    accent: 'english',
    gender: 'm',
    style: 'calm',
    confirmation: 'Voice replies are now set to Calm Mentor.',
  },
  {
    value: 'radio_host',
    label: 'Radio Host',
    group: 'Men',
    description: 'Smooth and presentational, with clear projection.',
    previewText: 'Welcome back. Let us line up the issue and get straight to the fix.',
    preferBrowser: false,
    backendVoice: 'ballad',
    rate: 0.97,
    pitch: 0.9,
    accent: 'english',
    gender: 'm',
    style: 'broadcast',
    confirmation: 'Voice replies are now set to Radio Host.',
  },
  {
    value: 'deep_presenter',
    label: 'Deep Presenter',
    group: 'Men',
    description: 'Lower-pitched, confident, and dramatic without sounding robotic.',
    previewText: 'We have the details we need. Now let us execute the right fix.',
    preferBrowser: false,
    backendVoice: 'onyx',
    rate: 0.93,
    pitch: 0.84,
    accent: 'english',
    gender: 'm',
    style: 'deep',
    confirmation: 'Voice replies are now set to Deep Presenter.',
  },
  {
    value: 'noir_detective',
    label: 'Noir Detective',
    group: 'Inspired styles',
    description: 'A gritty investigation vibe, inspired by genre, not a real actor.',
    previewText: 'Something is off in this folder. Let us follow the clues and clean it up.',
    preferBrowser: false,
    backendVoice: 'onyx',
    rate: 0.9,
    pitch: 0.82,
    accent: 'english',
    gender: 'm',
    style: 'dramatic',
    confirmation: 'Voice replies are now set to Noir Detective.',
  },
  {
    value: 'fantasy_guardian',
    label: 'Fantasy Guardian',
    group: 'Inspired styles',
    description: 'Epic, protective, and slightly mystical without copying a character.',
    previewText: 'Stay close. I will guide you through this and keep the system safe.',
    preferBrowser: false,
    backendVoice: 'sage',
    rate: 0.92,
    pitch: 0.9,
    accent: 'english',
    gender: 'm',
    style: 'epic',
    confirmation: 'Voice replies are now set to Fantasy Guardian.',
  },
  {
    value: 'mecha_pilot',
    label: 'Mecha Pilot',
    group: 'Inspired styles',
    description: 'Fast and determined sci-fi action energy, original style.',
    previewText: 'Target identified. Beginning guided repair sequence now.',
    preferBrowser: false,
    backendVoice: 'coral',
    rate: 1.04,
    pitch: 0.96,
    accent: 'english',
    gender: 'n',
    style: 'action',
    confirmation: 'Voice replies are now set to Mecha Pilot.',
  },
]

export const VOICE_ENGINE_OPTIONS = [
  {
    value: 'auto',
    label: 'Auto voice routing',
    group: 'Recommended',
    description: 'Try the best matching engine for the selected preset first: Aivis for Japanese leaning voices, Chatterbox for expressive styles, XTTS as the durable multilingual baseline, then OpenAI or browser fallback.',
  },
  {
    value: 'aivis',
    label: 'AivisSpeech',
    group: 'Japanese',
    description: 'Best fit for Japanese-accented or anime-adjacent English presets when a local AivisSpeech engine is running.',
  },
  {
    value: 'chatterbox',
    label: 'Chatterbox Multilingual',
    group: 'Expressive',
    description: 'Use this when you want more expressive accents or more stylized voice replies from a configured local engine.',
  },
  {
    value: 'xtts',
    label: 'XTTS-v2',
    group: 'Multilingual',
    description: 'A durable multilingual baseline that works well as a general-purpose local reply engine.',
  },
  {
    value: 'melo',
    label: 'MeloTTS',
    group: 'Fast local',
    description: 'Fast generic local synthesis, useful for quick Indian-English or lightweight baseline testing.',
  },
  {
    value: 'orca',
    label: 'Picovoice Orca',
    group: 'Low latency',
    description: 'Good when you care more about fast local conversation turn-taking than rich cloud voices.',
  },
  {
    value: 'azure_container',
    label: 'Azure speech container',
    group: 'Enterprise',
    description: 'Best for enterprise or on-prem deployments where you want containerized speech instead of a hosted voice API.',
  },
  {
    value: 'openai',
    label: 'OpenAI TTS',
    group: 'Cloud',
    description: 'Use the OpenAI voice stack directly for cleaner hosted synthesis when a local engine is not configured.',
  },
  {
    value: 'browser',
    label: 'Windows/browser voice',
    group: 'Local fallback',
    description: 'Use the built-in browser speech voice on this machine instead of a backend engine.',
  },
]

const FEMALE_HINTS = /(female|zira|aria|ava|samantha|serena|hazel|susan|sonia|libby|natasha|heera|priya|sara|jenny|shimmer|nova|nanami|haruka|sayaka|ayumi|yui|kyoko|mizuki)/i
const MALE_HINTS = /(male|david|mark|guy|james|george|richard|ryan|ash|echo|onyx|sage|daniel|matthew|neil|arthur|thomas|adam)/i
const JAPANESE_HINTS = /(japanese|japan|nanami|haruka|sayaka|ayumi|yui|kyoko|mizuki|ichiro)/i
const BRITISH_HINTS = /(gb|british|uk|england|libby|hazel|george|arthur)/i
const WARM_HINTS = /(warm|soft|friend|story|shimmer|nova|fable)/i
const DEEP_HINTS = /(deep|onyx|echo|sage|radio|presenter|noir|bass)/i
const PROFILE_MAP = Object.fromEntries(VOICE_PROFILE_OPTIONS.map((option) => [option.value, option]))
const ENGINE_MAP = Object.fromEntries(VOICE_ENGINE_OPTIONS.map((option) => [option.value, option]))

export function normalizeVoiceProfile(value) {
  return PROFILE_MAP[value] ? value : DEFAULT_VOICE_PROFILE
}

export function normalizeVoiceEngine(value) {
  return ENGINE_MAP[value] ? value : DEFAULT_VOICE_ENGINE
}

export function getVoiceProfile(value) {
  return PROFILE_MAP[normalizeVoiceProfile(value)]
}

export function getVoiceEngineOption(value) {
  return ENGINE_MAP[normalizeVoiceEngine(value)]
}

export function buildVoicePreviewText(profileValue) {
  return getVoiceProfile(profileValue).previewText
}

function scoreVoiceForProfile(voice, profile) {
  const name = String(voice?.name || '')
  const lang = String(voice?.lang || '')
  const lowerName = name.toLowerCase()
  const lowerLang = lang.toLowerCase()
  let score = 0

  if (profile.accent === 'japanese') {
    if (lowerLang === 'en-jp' || lowerLang === 'en_jp') score += 260
    if (/^ja[-_]jp$/i.test(lang)) score += 180
    if (JAPANESE_HINTS.test(name)) score += 120
    if (/^en/i.test(lang)) score += 40
  } else if (profile.accent === 'british') {
    if (/^en[-_]gb$/i.test(lang)) score += 220
    if (BRITISH_HINTS.test(lowerName) || BRITISH_HINTS.test(lowerLang)) score += 120
    if (/^en/i.test(lang)) score += 50
  } else if (/^en/i.test(lang)) {
    score += 140
  }

  if (profile.gender === 'f') {
    if (FEMALE_HINTS.test(name)) score += 120
  } else if (profile.gender === 'm') {
    if (MALE_HINTS.test(name)) score += 120
  } else if (/^en/i.test(lang)) {
    score += 30
  }

  if (profile.style === 'warm' || profile.style === 'soft' || profile.style === 'calm') {
    if (WARM_HINTS.test(name)) score += 40
  }

  if (profile.style === 'deep' || profile.style === 'dramatic' || profile.style === 'broadcast' || profile.style === 'epic') {
    if (DEEP_HINTS.test(name)) score += 60
  }

  if (profile.style === 'bright' || profile.style === 'playful' || profile.style === 'sparkly') {
    if (FEMALE_HINTS.test(name)) score += 35
    if (/^en/i.test(lang)) score += 20
  }

  if (!score && (/^en/i.test(lang) || /english/i.test(name))) {
    score += 50
  }

  return score
}

export function findPreferredSpeechVoice(voices, profileValue) {
  const profile = getVoiceProfile(profileValue)
  const ranked = (Array.isArray(voices) ? voices : [])
    .map((voice) => ({ voice, score: scoreVoiceForProfile(voice, profile) }))
    .filter((entry) => entry.score > 0)
    .sort((left, right) => right.score - left.score)

  return ranked[0]?.voice || null
}

export function resolveVoiceProfileFromPrompt(text) {
  const normalized = String(text || '').trim().toLowerCase()
  if (!normalized) return null

  const looksLikeVoiceRequest = (
    /\b(change|switch|set|use|make|sound|select)\b/.test(normalized)
    && /\b(voice|accent|voice replies|voice reply|tts|speech)\b/.test(normalized)
  ) || /\bsound like\b/.test(normalized)

  if (!looksLikeVoiceRequest) return null

  if (/\b(japan|japanese|japnese|janpense|jpanese|kawaii|anime)\b/.test(normalized)) {
    return 'japanese_bright'
  }
  if (/\b(british|uk|england)\b/.test(normalized)) {
    return 'british_lady'
  }
  if (/\b(deep|manly|male|bass|baritone|deep man)\b/.test(normalized)) {
    return 'deep_presenter'
  }
  if (/\b(boy|young man|student guy)\b/.test(normalized)) {
    return 'friendly_student'
  }
  if (/\b(lady|woman|female|girl|cute|soft|warm)\b/.test(normalized)) {
    return 'soft_english'
  }
  if (/\b(space|captain|sci fi|scifi)\b/.test(normalized)) {
    return 'space_captain'
  }
  if (/\b(sol)\b/.test(normalized) || (/\b(chatgpt)\b/.test(normalized) && /\bvoice\b/.test(normalized))) {
    return 'sol_inspired'
  }
  if (/\b(noir|detective)\b/.test(normalized)) {
    return 'noir_detective'
  }
  if (/\b(default|neutral|normal|standard)\b/.test(normalized)) {
    return 'neutral'
  }

  return null
}
