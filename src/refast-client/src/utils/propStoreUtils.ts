/**
 * Shared utilities for prop store operations used by both
 * ComponentRenderer and individual components (e.g. Input, Textarea).
 * 
 * Separated to avoid circular imports:
 *   ComponentRenderer → registry → input → ComponentRenderer (circular!)
 *   ComponentRenderer → propStoreUtils (ok)
 *   input → propStoreUtils (ok)
 */
import { propStore, PropStoreInterface } from '../state/PropStore';
import { isSafeObjectKey } from './index';

/**
 * Apply a save_prop directive to store event data in the prop store immediately.
 * Used by the action execution engine for SaveProp actions.
 *
 * @param saveProp - String key or object mapping event keys to store keys
 * @param eventData - The extracted event data
 * @param store - Prop store instance (defaults to the global singleton; injectable for tests)
 */
export function applySaveProp(
  saveProp: string | Record<string, string>,
  eventData: Record<string, unknown>,
  store: PropStoreInterface = propStore,
): void {
  if (typeof saveProp === 'string') {
    if (isSafeObjectKey(saveProp)) {
      store.set(saveProp, eventData.value);
    }
  } else if (typeof saveProp === 'object' && saveProp !== null) {
    for (const [eventKey, storeKey] of Object.entries(saveProp)) {
      if (!isSafeObjectKey(eventKey) || !isSafeObjectKey(storeKey)) {
        continue;
      }
      if (Object.prototype.hasOwnProperty.call(eventData, eventKey)) {
        store.set(storeKey, eventData[eventKey]);
      }
    }
  }
}
