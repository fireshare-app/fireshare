import BlockIcon from '@mui/icons-material/Block'
import CloudUploadOutlinedIcon from '@mui/icons-material/CloudUploadOutlined'
import HourglassEmptyIcon from '@mui/icons-material/HourglassEmpty'
import { plural } from '../../common/trash'

const CLOSED = {
  limit: (closed, info) => ({
    icon: HourglassEmptyIcon,
    title: 'That’s the limit for now',
    description: `You can upload ${plural(info.uploads_per_hour, 'file')} an hour. Try again in about ${plural(closed.minutes, 'minute')}.`,
  }),
  full: () => ({
    icon: CloudUploadOutlinedIcon,
    title: 'Uploads are paused',
    description: 'Quick Share is out of space. Room opens up as older uploads are deleted, so try again later.',
  }),
  blocked: () => ({
    icon: BlockIcon,
    title: 'You can’t upload here',
    description: 'This server doesn’t take uploads from your connection. Links you were sent still open.',
  }),
}

/** Why this visitor can't upload now, as an empty state's words and icon. */
export default function closedReasons(info) {
  return (CLOSED[info.closed.code] || CLOSED.full)(info.closed, info)
}
