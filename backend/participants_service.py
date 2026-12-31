"""
Servicio para gestionar participantes de reuniones.
"""

from database import execute_query
import logging

logger = logging.getLogger(__name__)

def add_recording_participants(recording_id, participants_data):
    """
    Agrega participantes a una grabación.
    
    Args:
        recording_id: ID de la grabación
        participants_data: Lista de diccionarios con información de participantes
                          [{ user_id, is_internal, participant_name }]
    
    Returns:
        dict: Resultado de la operación
    """
    try:
        if not recording_id or not participants_data:
            return {
                'success': False,
                'error': 'recording_id and participants_data are required'
            }
        
        # Validar que participants_data sea una lista
        if not isinstance(participants_data, list):
            return {
                'success': False,
                'error': 'participants_data must be a list'
            }
        
        participants_count = 0
        
        for participant in participants_data:
            is_internal = participant.get('is_internal', True)
            
            # Validar datos según tipo de participante
            if is_internal:
                user_id = participant.get('user_id')
                if not user_id:
                    continue  # Saltar participantes internos sin user_id
                
                query = """
                    INSERT INTO recording_participants 
                    (recording_id, user_id, is_internal, participant_name, speaker_label)
                    VALUES (%s, %s, %s, %s, %s)
                """
                params = (
                    recording_id,
                    user_id,
                    True,
                    None,
                    participant.get('speaker_label')
                )
                
                result = execute_query(query, params)
                if result is not None:
                    participants_count += 1
                    
            else:
                participant_name = participant.get('participant_name')
                if not participant_name or not participant_name.strip():
                    continue  # Saltar participantes externos sin nombre
                
                query = """
                    INSERT INTO recording_participants 
                    (recording_id, user_id, is_internal, participant_name, speaker_label)
                    VALUES (%s, %s, %s, %s, %s)
                """
                params = (
                    recording_id,
                    None,
                    False,
                    participant_name.strip(),
                    participant.get('speaker_label')
                )
                
                result = execute_query(query, params)
                if result is not None:
                    participants_count += 1
        
        # Retornar resultado
        if participants_count > 0:
            return {
                'success': True,
                'participants_added': participants_count,
                'message': f'{participants_count} participants added successfully'
            }
        else:
            return {
                'success': False,
                'error': 'No valid participants to insert'
            }
            
    except Exception as e:
        logger.error(f"Error adding recording participants: {str(e)}")
        return {
            'success': False,
            'error': str(e)
        }


def get_recording_participants(recording_id):
    """
    Obtiene los participantes de una grabación.
    
    Args:
        recording_id: ID de la grabación
    
    Returns:
        dict: Resultado con lista de participantes
    """
    try:
        if not recording_id:
            return {
                'success': False,
                'error': 'recording_id is required'
            }
        
        # Obtener participantes con información de usuarios (si son internos)
        query = """
            SELECT 
                rp.id,
                rp.recording_id,
                rp.user_id,
                rp.is_internal,
                rp.participant_name,
                rp.speaker_label,
                u.first_name,
                u.last_name,
                u.email
            FROM recording_participants rp
            LEFT JOIN users u ON rp.user_id = u.id
            WHERE rp.recording_id = %s
        """
        
        rows = execute_query(query, (recording_id,), fetch_all=True)
        
        # Si rows es None, tratar como lista vacia (no hay participantes o error menor)
        if rows is None:
            logger.warning(f"No participants found or query issue for recording {recording_id}")
            rows = []
        
        participants = []
        
        for row in rows:
            if row['is_internal'] and row.get('first_name'):
                # Participante interno (usuario del sistema)
                participants.append({
                    'id': row['id'],
                    'user_id': row['user_id'],
                    'name': f"{row['first_name']} {row['last_name']}",
                    'email': row['email'],
                    'is_internal': True,
                    'speaker_label': row.get('speaker_label')
                })
            else:
                # Participante externo
                participants.append({
                    'id': row['id'],
                    'user_id': None,
                    'name': row['participant_name'],
                    'email': None,
                    'is_internal': False,
                    'speaker_label': row.get('speaker_label')
                })
        
        return {
            'success': True,
            'participants': participants
        }
        
    except Exception as e:
        logger.error(f"Error getting recording participants: {str(e)}")
        return {
            'success': False,
            'error': str(e),
            'participants': []
        }


def remove_recording_participants(recording_id):
    """
    Elimina todos los participantes de una grabación.
    
    Args:
        recording_id: ID de la grabación
    
    Returns:
        dict: Resultado de la operación
    """
    try:
        if not recording_id:
            return {
                'success': False,
                'error': 'recording_id is required'
            }
        
        query = "DELETE FROM recording_participants WHERE recording_id = %s"
        result = execute_query(query, (recording_id,))
        
        if result is not None:
            return {
                'success': True,
                'message': 'Participants removed successfully',
                'rows_deleted': result
            }
        else:
            return {
                'success': False,
                'error': 'Failed to delete participants'
            }
        
    except Exception as e:
        logger.error(f"Error removing recording participants: {str(e)}")
        return {
            'success': False,
            'error': str(e)
        }


def update_participant_speaker_label(participant_id, speaker_label):
    """
    Actualiza el speaker_label de un participante.
    Esto mapea un speaker de Speechmatics (S1, S2, etc.) a un participante.
    
    Args:
        participant_id: ID del participante en recording_participants
        speaker_label: Etiqueta del speaker (ej: "S1", "S2")
    
    Returns:
        dict: Resultado de la operación
    """
    try:
        if not participant_id:
            return {
                'success': False,
                'error': 'participant_id is required'
            }
        
        query = """
            UPDATE recording_participants
            SET speaker_label = %s
            WHERE id = %s
            RETURNING id, recording_id, user_id, participant_name, speaker_label
        """
        
        result = execute_query(query, (speaker_label, participant_id), fetch_one=True)
        
        if result:
            return {
                'success': True,
                'participant': dict(result)
            }
        else:
            return {
                'success': False,
                'error': 'Participant not found'
            }
        
    except Exception as e:
        logger.error(f"Error updating participant speaker label: {str(e)}")
        return {
            'success': False,
            'error': str(e)
        }


def remove_participant_by_id(participant_id):
    """
    Elimina un participante específico por su ID.
    
    Args:
        participant_id: ID del participante en recording_participants
    
    Returns:
        dict: Resultado de la operación
    """
    try:
        if not participant_id:
            return {
                'success': False,
                'error': 'participant_id is required'
            }
        
        query = "DELETE FROM recording_participants WHERE id = %s"
        result = execute_query(query, (participant_id,))
        
        if result is not None and result > 0:
            return {
                'success': True,
                'message': 'Participant removed successfully'
            }
        else:
            return {
                'success': False,
                'error': 'Participant not found or already deleted'
            }
        
    except Exception as e:
        logger.error(f"Error removing participant {participant_id}: {str(e)}")
        return {
            'success': False,
            'error': str(e)
        }


def update_speaker_mappings(recording_id, mappings):
    """
    Actualiza el mapeo de speakers para multiples participantes de una grabacion.
    
    Args:
        recording_id: ID de la grabacion
        mappings: Lista de diccionarios con {participant_id, speaker_label}
                  Ejemplo: [{"participant_id": 1, "speaker_label": "S1"}, ...]
    
    Returns:
        dict: Resultado de la operación
    """
    try:
        if not recording_id or not mappings:
            return {
                'success': False,
                'error': 'recording_id and mappings are required'
            }
        
        if not isinstance(mappings, list):
            return {
                'success': False,
                'error': 'mappings must be a list'
            }
        
        updated_count = 0
        
        for mapping in mappings:
            participant_id = mapping.get('participant_id')
            speaker_label = mapping.get('speaker_label')
            
            if not participant_id:
                continue
            
            # Verificar que el participante pertenece a esta grabacion
            query = """
                UPDATE recording_participants
                SET speaker_label = %s
                WHERE id = %s AND recording_id = %s
            """
            
            result = execute_query(query, (speaker_label, participant_id, recording_id))
            if result and result > 0:
                updated_count += 1
        
        return {
            'success': True,
            'updated_count': updated_count,
            'message': f'{updated_count} speaker mappings updated'
        }
        
    except Exception as e:
        logger.error(f"Error updating speaker mappings: {str(e)}")
        return {
            'success': False,
            'error': str(e)
        }


def add_single_participant(recording_id, participant_data):
    """
    Añade un único participante a una grabación.
    
    Args:
        recording_id: ID de la grabación
        participant_data: Diccionario con información del participante
                         { user_id, is_internal, participant_name }
    
    Returns:
        dict: Resultado de la operación con el ID del participante creado
    """
    try:
        if not recording_id or not participant_data:
            return {
                'success': False,
                'error': 'recording_id and participant_data are required'
            }
        
        is_internal = participant_data.get('is_internal', True)
        
        if is_internal:
            user_id = participant_data.get('user_id')
            if not user_id:
                return {
                    'success': False,
                    'error': 'user_id is required for internal participants'
                }
            
            # Verificar si ya existe este participante
            check_query = """
                SELECT id FROM recording_participants 
                WHERE recording_id = %s AND user_id = %s
            """
            existing = execute_query(check_query, (recording_id, user_id), fetch_one=True)
            if existing:
                return {
                    'success': False,
                    'error': 'This participant is already in the recording'
                }
            
            query = """
                INSERT INTO recording_participants 
                (recording_id, user_id, is_internal, participant_name, speaker_label)
                VALUES (%s, %s, %s, %s, %s)
                RETURNING id
            """
            params = (
                recording_id,
                user_id,
                True,
                None,
                participant_data.get('speaker_label')
            )
        else:
            participant_name = participant_data.get('participant_name')
            if not participant_name or not participant_name.strip():
                return {
                    'success': False,
                    'error': 'participant_name is required for external participants'
                }
            
            query = """
                INSERT INTO recording_participants 
                (recording_id, user_id, is_internal, participant_name, speaker_label)
                VALUES (%s, %s, %s, %s, %s)
                RETURNING id
            """
            params = (
                recording_id,
                None,
                False,
                participant_name.strip(),
                participant_data.get('speaker_label')
            )
        
        result = execute_query(query, params, fetch_one=True)
        
        if result:
            return {
                'success': True,
                'participant_id': result['id'],
                'message': 'Participant added successfully'
            }
        else:
            return {
                'success': False,
                'error': 'Failed to add participant'
            }
            
    except Exception as e:
        logger.error(f"Error adding single participant: {str(e)}")
        return {
            'success': False,
            'error': str(e)
        }


def get_speaker_mapping(recording_id):
    """
    Obtiene el mapeo de speakers a participantes para una grabacion.
    Retorna un diccionario donde la clave es el speaker_label y el valor es el nombre.
    
    Args:
        recording_id: ID de la grabacion
    
    Returns:
        dict: Mapeo de speaker_label a nombre del participante
              Ejemplo: {"S1": "Juan Perez", "S2": "Maria Garcia"}
    """
    try:
        if not recording_id:
            return {}
        
        query = """
            SELECT 
                rp.speaker_label,
                CASE 
                    WHEN rp.is_internal AND u.id IS NOT NULL 
                    THEN CONCAT(u.first_name, ' ', u.last_name)
                    ELSE rp.participant_name
                END as participant_name
            FROM recording_participants rp
            LEFT JOIN users u ON rp.user_id = u.id
            WHERE rp.recording_id = %s AND rp.speaker_label IS NOT NULL
        """
        
        rows = execute_query(query, (recording_id,), fetch_all=True)
        
        if not rows:
            return {}
        
        mapping = {}
        for row in rows:
            if row['speaker_label'] and row['participant_name']:
                mapping[row['speaker_label']] = row['participant_name']
        
        return mapping
        
    except Exception as e:
        logger.error(f"Error getting speaker mapping: {str(e)}")
        return {}


def get_dialogues_with_names(recording_id, dialogues):
    """
    Reemplaza los speaker labels en los dialogos con los nombres de los participantes.
    
    Args:
        recording_id: ID de la grabacion
        dialogues: Lista de dialogos con formato [{"speaker": "S1", "text": "..."}]
    
    Returns:
        list: Dialogos con nombres de participantes en lugar de speaker labels
    """
    try:
        if not dialogues:
            return dialogues
        
        # Obtener mapeo de speakers
        mapping = get_speaker_mapping(recording_id)
        
        if not mapping:
            return dialogues
        
        # Crear copia de dialogos con nombres
        named_dialogues = []
        for dialogue in dialogues:
            new_dialogue = dict(dialogue)
            speaker = dialogue.get('speaker')
            
            # Intentar mapear el speaker a un nombre
            if speaker and speaker in mapping:
                new_dialogue['speaker_name'] = mapping[speaker]
                new_dialogue['original_speaker'] = speaker
            else:
                # Mantener el speaker original si no hay mapeo
                new_dialogue['speaker_name'] = f"Speaker {speaker}" if speaker else "Unknown"
                new_dialogue['original_speaker'] = speaker
            
            named_dialogues.append(new_dialogue)
        
        return named_dialogues
        
    except Exception as e:
        logger.error(f"Error mapping dialogues with names: {str(e)}")
        return dialogues


def get_unique_speakers_from_dialogues(dialogues):
    """
    Extrae los speakers unicos de los dialogos de una transcripcion.
    
    Args:
        dialogues: Lista de dialogos con formato [{"speaker": "S1", "text": "..."}]
    
    Returns:
        list: Lista de speakers unicos ordenados (ej: ["S1", "S2", "S3"])
    """
    if not dialogues:
        return []
    
    speakers = set()
    for dialogue in dialogues:
        speaker = dialogue.get('speaker')
        if speaker:
            speakers.add(speaker)
    
    # Ordenar speakers naturalmente (S1, S2, S10, no S1, S10, S2)
    return sorted(list(speakers), key=lambda x: (len(x), x))
