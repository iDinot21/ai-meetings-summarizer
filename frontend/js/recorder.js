/* AUDIO RECORDER MODULE
 * Soporta captura de:
 * - Microfono (getUserMedia)
 * - Audio del sistema (getDisplayMedia)
 * - Ambos combinados
 * 
 * Cumple con politicas de seguridad del navegador:
 * - Requiere HTTPS en produccion
 * - Requiere interaccion del usuario (click)
 * - Muestra dialogos de permisos del navegador
 */

class AudioRecorder {
    constructor() {
        this.mediaRecorder = null;
        this.audioChunks = [];
        this.micStream = null;
        this.systemStream = null;
        this.combinedStream = null;
        this.audioContext = null;
        this.isRecording = false;
        this.recordingType = null; // 'microphone', 'system', 'both'
    }

    /**
     * Verifica si el navegador soporta las APIs necesarias
     * @returns {Object} Objeto con estado de soporte de cada funcionalidad
     */
    static checkBrowserSupport() {
        return {
            getUserMedia: !!(navigator.mediaDevices && navigator.mediaDevices.getUserMedia),
            getDisplayMedia: !!(navigator.mediaDevices && navigator.mediaDevices.getDisplayMedia),
            mediaRecorder: !!window.MediaRecorder,
            audioContext: !!(window.AudioContext || window.webkitAudioContext),
            isSecureContext: window.isSecureContext
        };
    }

    /**
     * Obtiene mensaje de error amigable basado en el tipo de error
     * @param {Error} error - Error capturado
     * @returns {string} Mensaje de error para mostrar al usuario
     */
    static getErrorMessage(error) {
        if (error.name === 'NotAllowedError') {
            return 'Permission denied. Please allow access to audio when prompted.';
        }
        if (error.name === 'NotFoundError') {
            return 'No audio device found. Please check your microphone connection.';
        }
        if (error.name === 'NotSupportedError') {
            return 'Your browser does not support this feature. Please use Chrome or Edge.';
        }
        if (error.name === 'NotReadableError') {
            return 'Audio device is busy. Please close other applications using the microphone.';
        }
        if (error.name === 'OverconstrainedError') {
            return 'Could not satisfy audio constraints. Please try with different settings.';
        }
        if (error.message && error.message.includes('secure context')) {
            return 'This feature requires HTTPS. Audio capture is not available on HTTP.';
        }
        return error.message || 'An unknown error occurred while accessing audio.';
    }

    /**
     * Obtiene el tipo MIME soportado por el navegador
     * @returns {string} Tipo MIME soportado
     */
    _getSupportedMimeType() {
        const types = [
            'audio/webm;codecs=opus',
            'audio/webm',
            'audio/ogg;codecs=opus',
            'audio/mp4',
            'audio/wav'
        ];
        
        for (const type of types) {
            if (MediaRecorder.isTypeSupported(type)) {
                return type;
            }
        }
        return '';
    }

    /**
     * Captura audio del microfono
     * @param {Object} options - Opciones de captura
     * @returns {Promise<MediaStream>} Stream del microfono
     */
    async _captureMicrophone(options = {}) {
        // En modo combinado (both), desactivamos AGC y noise suppression
        // para evitar que el navegador reduzca el volumen del mic
        // cuando detecta el audio del sistema
        const isCombinedMode = options.combinedMode || false;
        
        const constraints = {
            audio: {
                channelCount: 1,
                sampleRate: { ideal: 48000 },
                // En modo combinado, AGC puede causar que el mic suene lejano
                // porque intenta "compensar" el audio del sistema
                echoCancellation: !isCombinedMode,
                noiseSuppression: !isCombinedMode,
                autoGainControl: !isCombinedMode,
                // Forzar alta calidad
                latency: { ideal: 0 },
                volume: { ideal: 1.0 }
            }
        };

        this.micStream = await navigator.mediaDevices.getUserMedia(constraints);
        return this.micStream;
    }

    /**
     * Captura audio del sistema via compartir pantalla/pestana
     * El usuario debe seleccionar una pestana/ventana y marcar "Share audio"
     * @returns {Promise<MediaStream|null>} Stream del sistema o null si no hay audio
     */
    async _captureSystemAudio() {
        // getDisplayMedia requiere video, pero podemos ignorarlo despues
        const constraints = {
            video: {
                displaySurface: 'browser' // Preferir pestana del navegador
            },
            audio: {
                echoCancellation: false,
                noiseSuppression: false,
                sampleRate: 48000,
                channelCount: 2
            },
            // Preferir captura de audio del sistema
            preferCurrentTab: false,
            selfBrowserSurface: 'include',
            systemAudio: 'include',
            surfaceSwitching: 'include'
        };

        try {
            this.systemStream = await navigator.mediaDevices.getDisplayMedia(constraints);
            
            // Detener el track de video (no lo necesitamos)
            const videoTracks = this.systemStream.getVideoTracks();
            videoTracks.forEach(track => track.stop());

            // Verificar si hay audio
            const audioTracks = this.systemStream.getAudioTracks();
            if (audioTracks.length === 0) {
                console.warn('No system audio track available. User may not have selected "Share audio".');
                return null;
            }

            // Crear un nuevo stream solo con audio
            return new MediaStream(audioTracks);

        } catch (error) {
            // Si el usuario cancela, no es un error critico
            throw error;
        }
    }

    /**
     * Combina multiples streams de audio en uno solo
     * @param {MediaStream[]} streams - Array de streams a combinar
     * @param {Object} options - Opciones de mezcla
     * @returns {MediaStream} Stream combinado
     */
    _combineStreams(streams, options = {}) {
        if (streams.length === 0) {
            throw new Error('No audio streams to combine');
        }

        if (streams.length === 1) {
            return streams[0];
        }

        // Crear AudioContext con sampleRate explicito para consistencia
        const AudioContextClass = window.AudioContext || window.webkitAudioContext;
        this.audioContext = new AudioContextClass({
            sampleRate: 48000 // Forzar 48kHz para consistencia entre entornos
        });
        
        const destination = this.audioContext.createMediaStreamDestination();

        // Configuracion de ganancia por tipo de fuente
        // El microfono necesita mas ganancia cuando se mezcla con audio del sistema
        const gainSettings = {
            microphone: options.micGain || 2.5,  // Amplificar microfono
            system: options.systemGain || 0.8     // Reducir ligeramente sistema
        };

        streams.forEach((stream, index) => {
            const source = this.audioContext.createMediaStreamSource(stream);
            
            // Crear nodo de ganancia para ajustar volumen
            const gainNode = this.audioContext.createGain();
            
            // El primer stream es el microfono cuando type='both'
            // (ver orden en startRecording: mic primero, system despues)
            const isMicStream = index === 0 && streams.length > 1;
            gainNode.gain.value = isMicStream ? gainSettings.microphone : gainSettings.system;
            
            // Agregar compresor para evitar clipping y nivelar volumen
            const compressor = this.audioContext.createDynamicsCompressor();
            compressor.threshold.value = -24;
            compressor.knee.value = 30;
            compressor.ratio.value = 12;
            compressor.attack.value = 0.003;
            compressor.release.value = 0.25;
            
            source.connect(gainNode);
            gainNode.connect(compressor);
            compressor.connect(destination);
        });

        this.combinedStream = destination.stream;
        return this.combinedStream;
    }

    /**
     * Inicia la grabacion segun el tipo especificado
     * @param {string} type - Tipo de grabacion: 'microphone', 'system', 'both'
     * @returns {Promise<Object>} Resultado con info de la captura
     */
    async startRecording(type = 'microphone') {
        // Validar soporte del navegador
        const support = AudioRecorder.checkBrowserSupport();
        
        if (!support.isSecureContext) {
            throw new Error('Audio capture requires HTTPS. Please access the site via HTTPS.');
        }

        if (!support.getUserMedia) {
            throw new Error('Your browser does not support audio capture.');
        }

        if ((type === 'system' || type === 'both') && !support.getDisplayMedia) {
            throw new Error('Your browser does not support system audio capture. Please use Chrome or Edge.');
        }

        this.recordingType = type;
        const streams = [];
        let hasSystemAudio = false;
        let hasMicAudio = false;

        try {
            // Capturar segun el tipo
            if (type === 'microphone' || type === 'both') {
                // En modo 'both', pasamos combinedMode=true para ajustar configuracion
                const micStream = await this._captureMicrophone({ 
                    combinedMode: type === 'both' 
                });
                streams.push(micStream);
                hasMicAudio = true;
            }

            if (type === 'system' || type === 'both') {
                const systemStream = await this._captureSystemAudio();
                if (systemStream) {
                    streams.push(systemStream);
                    hasSystemAudio = true;
                } else if (type === 'system') {
                    // Si solo se queria sistema y no hay audio, es error
                    throw new Error('No system audio available. Make sure to check "Share audio" when selecting what to share.');
                }
            }

            if (streams.length === 0) {
                throw new Error('No audio source available');
            }

            // Combinar streams si hay mas de uno
            const finalStream = this._combineStreams(streams);

            // Configurar MediaRecorder
            const mimeType = this._getSupportedMimeType();
            const options = mimeType ? {
                mimeType: mimeType,
                audioBitsPerSecond: 128000
            } : {};

            this.mediaRecorder = new MediaRecorder(finalStream, options);
            this.audioChunks = [];

            // Manejar datos disponibles
            this.mediaRecorder.ondataavailable = (event) => {
                if (event.data.size > 0) {
                    this.audioChunks.push(event.data);
                }
            };

            // Manejar fin de tracks (usuario detiene compartir)
            finalStream.getAudioTracks().forEach(track => {
                track.onended = () => {
                    if (this.isRecording) {
                        // Notificar que el track termino
                        if (this.onTrackEnded) {
                            this.onTrackEnded();
                        }
                    }
                };
            });

            // Iniciar grabacion
            this.mediaRecorder.start(1000); // Chunks cada segundo
            this.isRecording = true;

            if (typeof Logger !== 'undefined') {
                Logger.log(`Recording started (${type}): system=${hasSystemAudio}, mic=${hasMicAudio}`);
            }

            return {
                success: true,
                type: type,
                hasSystemAudio: hasSystemAudio,
                hasMicAudio: hasMicAudio,
                mimeType: this.mediaRecorder.mimeType
            };

        } catch (error) {
            // Limpiar en caso de error
            this.cleanup();
            throw error;
        }
    }

    /**
     * Detiene la grabacion y retorna el audio
     * @returns {Promise<Blob>} Blob con el audio grabado
     */
    stopRecording() {
        return new Promise((resolve, reject) => {
            if (!this.mediaRecorder || !this.isRecording) {
                reject(new Error('No recording in progress'));
                return;
            }

            this.mediaRecorder.onstop = () => {
                try {
                    // Crear blob de audio
                    const mimeType = this.mediaRecorder.mimeType || 'audio/webm';
                    const audioBlob = new Blob(this.audioChunks, { type: mimeType });
                    
                    if (typeof Logger !== 'undefined') {
                        Logger.log(`Recording stopped. Size: ${(audioBlob.size / 1024).toFixed(2)} KB`);
                    }
                    
                    // Limpiar recursos
                    this.cleanup();
                    
                    resolve(audioBlob);
                } catch (error) {
                    this.cleanup();
                    reject(error);
                }
            };

            this.mediaRecorder.onerror = (event) => {
                this.cleanup();
                reject(new Error('MediaRecorder error: ' + event.error));
            };

            this.mediaRecorder.stop();
        });
    }

    /**
     * Cancela la grabacion actual sin guardar
     */
    cancelRecording() {
        if (this.mediaRecorder && this.isRecording) {
            try {
                this.mediaRecorder.stop();
            } catch (e) {
                // Ignorar errores al detener
            }
        }
        this.cleanup();
    }

    /**
     * Limpia todos los recursos
     */
    cleanup() {
        // Detener tracks del microfono
        if (this.micStream) {
            this.micStream.getTracks().forEach(track => track.stop());
            this.micStream = null;
        }

        // Detener tracks del sistema
        if (this.systemStream) {
            this.systemStream.getTracks().forEach(track => track.stop());
            this.systemStream = null;
        }

        // Detener tracks combinados
        if (this.combinedStream) {
            this.combinedStream.getTracks().forEach(track => track.stop());
            this.combinedStream = null;
        }

        // Cerrar AudioContext
        if (this.audioContext) {
            try {
                this.audioContext.close();
            } catch (e) {
                // Ignorar errores al cerrar
            }
            this.audioContext = null;
        }

        this.audioChunks = [];
        this.mediaRecorder = null;
        this.isRecording = false;
        this.recordingType = null;
    }

    /**
     * Verifica si esta grabando actualmente
     * @returns {boolean}
     */
    getRecordingState() {
        return this.isRecording;
    }

    /**
     * Obtiene el tipo de grabacion actual
     * @returns {string|null}
     */
    getRecordingType() {
        return this.recordingType;
    }

    /**
     * Callback cuando un track termina inesperadamente
     * @param {Function} callback - Funcion a llamar
     */
    setOnTrackEnded(callback) {
        this.onTrackEnded = callback;
    }
}

// Exportar para uso global
window.AudioRecorder = AudioRecorder;
