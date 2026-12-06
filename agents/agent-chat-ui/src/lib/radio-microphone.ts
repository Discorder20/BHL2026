export type MicrophoneSession = {
  stream: MediaStream;
  recorder: MediaRecorder;
  pendingUploads: Promise<void>;
  uploadError: string | null;
};

export async function stopMicrophoneCapture(
  session: MicrophoneSession,
): Promise<void> {
  try {
    if (session.recorder.state !== "inactive") {
      await new Promise<void>((resolve) => {
        session.recorder.addEventListener("stop", () => resolve(), {
          once: true,
        });
        session.recorder.stop();
      });
    }
    await session.pendingUploads;
  } finally {
    session.stream.getTracks().forEach((track) => track.stop());
  }
}
