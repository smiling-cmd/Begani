import { useEffect, useRef, useState } from 'react';
import { Moon, Pause, Play, Repeat } from 'lucide-react';
import api from '../../api';
import { SOUNDS, createAmbientPlayer } from '../../utils/ambientSound';
import './FocusSleep.css';

const TIMERS = [
  { label: 'No timer', minutes: 0 },
  { label: '15 min', minutes: 15 },
  { label: '30 min', minutes: 30 },
  { label: '60 min', minutes: 60 },
];

export default function SleepSoundsCard() {
  const sleepTimeout = useRef(null);
  // Sleep tracks published in Resources. If there are none, the built-in generated sounds are used instead.
  const [tracks, setTracks] = useState([]);
  const [trackId, setTrackId] = useState(null);
  const [sound, setSound] = useState('rain');
  const [playing, setPlaying] = useState(false);
  const [volume, setVolume] = useState(50);
  const [timerMinutes, setTimerMinutes] = useState(30);
  const [notice, setNotice] = useState('');
  const [repeat, setRepeat] = useState(true);
  const [endsAt, setEndsAt] = useState(null);
  const [now, setNow] = useState(0);

  const [player] = useState(createAmbientPlayer);
  const audioRef = useRef(null);
  const getAudio = () => {
    if (!audioRef.current) {
      audioRef.current = new Audio();
      audioRef.current.loop = true; // updated by the Repeat switch
      audioRef.current.volume = 0.5;
    }
    return audioRef.current;
  };

  useEffect(() => () => {
    window.clearTimeout(sleepTimeout.current);
    player.dispose();
    audioRef.current?.pause();
  }, [player]);

  // Tick once a second while a sleep timer is running so the countdown is visible.
  useEffect(() => {
    if (!endsAt) return undefined;
    const tick = window.setInterval(() => setNow(Date.now()), 1000);
    return () => window.clearInterval(tick);
  }, [endsAt]);

  useEffect(() => {
    let live = true;
    api.get('/api/resources/')
      .then(({ data }) => {
        if (!live) return;
        const list = Array.isArray(data) ? data : data.results || [];
        const found = list
          .filter((item) => item.type === 'audio' && /sleep/i.test(item.category || ''))
          .map((item) => ({ id: item.id, label: item.title, src: item.audio_file || item.media_url || '' }))
          .filter((item) => item.src);
        setTracks(found);
        if (found.length) setTrackId(found[0].id);
      })
      .catch(() => { /* generated sounds still work */ });
    return () => { live = false; };
  }, []);

  const useTracks = tracks.length > 0;
  const options = useTracks ? tracks.map((item) => ({ key: item.id, label: item.label })) : SOUNDS;
  const current = useTracks ? trackId : sound;

  const stop = (message = '') => {
    window.clearTimeout(sleepTimeout.current);
    setEndsAt(null);
    player.stop();
    audioRef.current?.pause();
    setPlaying(false);
    setNotice(message);
  };

  const begin = async (kind) => {
    window.clearTimeout(sleepTimeout.current);
    let ok;
    if (useTracks) {
      const track = tracks.find((item) => item.id === kind);
      const audio = getAudio();
      audio.src = track.src;
      audio.loop = repeat;
      ok = await audio.play().then(() => true, () => false);
    } else {
      ok = await player.play(kind);
    }
    if (!ok) {
      setNotice('Could not play that sound. Please try again.');
      return;
    }
    setPlaying(true);
    setNotice('');
    if (timerMinutes > 0) {
      setNow(Date.now());
      setEndsAt(Date.now() + timerMinutes * 60 * 1000);
      sleepTimeout.current = window.setTimeout(() => stop('Sleep timer finished. Sleep well.'), timerMinutes * 60 * 1000);
    } else {
      setEndsAt(null);
    }
  };

  const toggleRepeat = () => {
    const next = !repeat;
    setRepeat(next);
    if (audioRef.current) audioRef.current.loop = next;
  };

  const chooseSound = (kind) => {
    if (useTracks) setTrackId(kind); else setSound(kind);
    if (playing) begin(kind);
  };

  const chooseTimer = (minutes) => {
    setTimerMinutes(minutes);
    if (playing) {
      window.clearTimeout(sleepTimeout.current);
      setEndsAt(minutes > 0 ? Date.now() + minutes * 60 * 1000 : null);
      setNow(Date.now());
      if (minutes > 0) {
        sleepTimeout.current = window.setTimeout(() => stop('Sleep timer finished. Sleep well.'), minutes * 60 * 1000);
      }
    }
  };

  const changeVolume = (event) => {
    const value = Number(event.target.value);
    setVolume(value);
    player.setVolume(value / 100);
    getAudio().volume = value / 100;
  };

  return (
    <section id="sleep-sounds" className="panel practice-card sleep-card" aria-labelledby="sleep-title">
      <span className="wellbeing-practice-kicker">Sleep &amp; Relaxation</span>
      <div className="section-title-row">
        <h2 id="sleep-title"><Moon size={21} aria-hidden="true" /> Calming sounds</h2>
        <span className="practice-pill">{playing ? 'Playing' : 'Ready'}</span>
      </div>
      <p className="practice-lead">Play gentle sounds while you wind down, study or rest. They loop quietly in the background.</p>

      <div className="practice-options">
        <div className="chip-row" role="group" aria-label="Sound">
          {options.map((item) => (
            <button
              type="button"
              key={item.key}
              className="practice-chip"
              aria-pressed={current === item.key}
              onClick={() => chooseSound(item.key)}
            >
              {item.label}
            </button>
          ))}
        </div>
        {useTracks && (
          <div className="chip-row" role="group" aria-label="Repeat">
            <button type="button" className="practice-chip" aria-pressed={repeat} onClick={toggleRepeat}>
              <Repeat size={14} aria-hidden="true" /> Repeat {repeat ? 'on' : 'off'}
            </button>
          </div>
        )}
        <div className="chip-row" role="group" aria-label="Sleep timer">
          {TIMERS.map((item) => (
            <button
              type="button"
              key={item.minutes}
              className="practice-chip"
              aria-pressed={timerMinutes === item.minutes}
              onClick={() => chooseTimer(item.minutes)}
            >
              {item.label}
            </button>
          ))}
        </div>
      </div>

      <label className="sound-volume">
        <span>Volume</span>
        <input type="range" min="5" max="100" value={volume} onChange={changeVolume} aria-label="Volume" />
      </label>

      <p className="practice-guide" role="status">
        {notice || (playing
          ? `${options.find((item) => item.key === current)?.label} is playing.${endsAt ? ` Stops in ${Math.max(0, Math.ceil((endsAt - now) / 1000)) >= 60 ? `${Math.ceil(Math.max(0, endsAt - now) / 60000)} min` : `${Math.max(0, Math.ceil((endsAt - now) / 1000))}s`}.` : ''}`
          : 'Choose a sound and press play.')}
      </p>

      <div className="practice-actions">
        <button type="button" className="button" onClick={playing ? () => stop() : () => begin(current)}>
          {playing ? <><Pause size={16} aria-hidden="true" /> Stop</> : <><Play size={16} aria-hidden="true" /> Play</>}
        </button>
      </div>
      <p className="practice-stat">{useTracks ? 'Sounds come from the Resources library. Find more there.' : 'Sounds are generated on your device, so they work without downloads.'}</p>
    </section>
  );
}
