import ToggleButton from '../ToggleButton/ToggleButton'
import './PollControls.css'
import eye from '../../assets/eye.svg'
import eyeSlash from '../../assets/eye-slash.svg'
// import locked from '../../assets/locked.svg'
// import unlocked from '../../assets/unlocked.svg'
import play from '../../assets/play.svg'
import stop from '../../assets/stop.svg'

export default function PollControls({showResults = false, onToggleResults, isOpen = false, onToggleOpen, busy = false, onAddTime, addTimeBusy = false, addTimeTitle = 'Add 30 seconds'}){
    const adding = busy || addTimeBusy
    return (
    <>
    <div className="poll-controls">
        {onAddTime && (
            <button
                type="button"
                className="poll-controls-add-time"
                onClick={onAddTime}
                disabled={adding}
                title={addTimeTitle}
            >
                +30s
            </button>
        )}
        <ToggleButton
            id='hidden-btn'
            on={eye}
            off={eyeSlash}
            active={showResults}
            onChange={onToggleResults}
            label={showResults ? 'Hide results' : 'Show results'}
            disabled={busy}
        />
        {/* TODO: add poll locking functionality to lock toggle button*/}
        {/* <ToggleButton id='open-btn' on={unlocked} off={locked} /> */}
        <ToggleButton
            id='play-btn'
            on={stop}
            off={play}
            active={isOpen}
            onChange={onToggleOpen}
            label={isOpen ? 'Close poll' : 'Open poll'}
            disabled={busy}
        />
    </div>
    </>)
}
