export function getGreeting(role = 'student') {
    const hour = new Date().getHours();

    let greeting;
    if (hour >= 5 && hour < 12) {
        greeting = 'Good morning';
    } else if (hour >= 12 && hour < 17) {
        greeting = 'Good afternoon';
    } else if (hour >= 17 && hour < 21) {
        greeting = 'Good evening';
    } else if (hour >= 21 && hour < 24) {
        greeting = 'Hope your evening is going well';
    } else if (hour >= 4 && hour < 5) {
        greeting = 'A fresh start awaits';
    } else {
        greeting = 'Welcome to the quiet hours';
    }

    const isLateNight = hour < 4;
    const message = isLateNight
        ? role === 'therapist'
            ? 'Working late? Remember to take a moment for yourself, too.'
            : "Can't sleep? We've got a little something to help you unwind."
        : '';

    return { greeting, message, isLateNight };
}